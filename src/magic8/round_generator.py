"""Round Generation Module: chooses the setup of a round at random.

A setup is everything that makes one round different from another: the
continuous plane, the cube's orientation, the starter, and the line type of
each task. How these are chosen is this module's secret. The rest of the
game only calls generate_round and reads the RoundSetup it returns.

The ruleset decides how many tasks there are and what kinds of line each one
allows. This module chooses the exact line type for each task.
"""

import random
from collections.abc import Collection
from dataclasses import dataclass

from magic8.lines import X_AXIS, Y_AXIS, Z_AXIS, Coord, Plane, TaskSolver
from magic8.ruleset import (CUBE_SIZE, STANDARD_RULESET, Ruleset, TaskKind,
                            TaskType)

# Orientations are numbered from 0 to ORIENTATION_COUNT - 1.
ORIENTATION_COUNT = 384

# The line types that run along each axis.
_HALF_ORTHOGONALS: dict[int, TaskType] = {
    X_AXIS: TaskType.HALF_ORTHOGONAL_X,
    Y_AXIS: TaskType.HALF_ORTHOGONAL_Y,
    Z_AXIS: TaskType.HALF_ORTHOGONAL_Z,
}

_ORTHOGONALS: dict[int, TaskType] = {
    X_AXIS: TaskType.ORTHOGONAL_X,
    Y_AXIS: TaskType.ORTHOGONAL_Y,
    Z_AXIS: TaskType.ORTHOGONAL_Z,
}

# The two diagonals that use each pair of axes.
_DIAGONALS: dict[Plane, list[TaskType]] = {
    Plane.XY: [TaskType.DIAGONAL_XY_SAME, TaskType.DIAGONAL_XY_DIFF],
    Plane.XZ: [TaskType.DIAGONAL_XZ_SAME, TaskType.DIAGONAL_XZ_DIFF],
    Plane.YZ: [TaskType.DIAGONAL_YZ_SAME, TaskType.DIAGONAL_YZ_DIFF],
}

_TRIAGONALS: list[TaskType] = [
    TaskType.TRIAGONAL_XYZ_SAME,
    TaskType.TRIAGONAL_XY_SAME_Z_DIFF,
    TaskType.TRIAGONAL_XZ_SAME_Y_DIFF,
    TaskType.TRIAGONAL_YZ_SAME_X_DIFF,
]


@dataclass(frozen=True)
class TaskConfig:
    """One task in a round.

    task_type: The line (or complement) the player must complete.
    extra_count: How many numbers from the line, besides the starter, the
        player adds together before the subtraction step. Task 1 has none.
    """

    task_type: TaskType
    extra_count: int


@dataclass(frozen=True)
class RoundSetup:
    """The choices that make up one round.

    continuous_plane: The two axes the task definitions are based on.
    orientation: Which of the cube's orientations to use, from 0 to
        ORIENTATION_COUNT - 1. It is not applied to the cube yet, because
        the orientations have not been defined.
    starter: The cell whose number is shown from the start.
    tasks: The round's tasks, in order.
    """

    continuous_plane: Plane
    orientation: int
    starter: Coord
    tasks: list[TaskConfig]


def generate_round(ruleset: Ruleset = STANDARD_RULESET,
                   used_starters: Collection[Coord] = (),
                   rng: random.Random | None = None) -> RoundSetup:
    """Choose a round at random.

    Args:
        ruleset: The rules the round must follow.
        used_starters: Cells that must not be chosen as the starter. The
            caller keeps track of these and decides when to clear them.
        rng: The source of random choices. Pass random.Random(seed) to get
            the same round every time; leave it out for a different round
            each time.

    Raises:
        ValueError: If every cell is in used_starters, the ruleset has no
            tasks, or no starter was found with a line for every task.
    """
    if ruleset.tasks_per_round == 0:
        raise ValueError("The ruleset must have at least one task")
    if rng is None:
        rng = random.Random()

    plane = rng.choice(list(Plane))
    orientation = rng.randrange(ORIENTATION_COUNT)

    # Not every cell has a continuous diagonal or triagonal, so a ruleset
    # that asks for one may need to try several starters. Every cell works
    # for the standard ruleset.
    for starter in _shuffle_available_starters(used_starters, rng):
        task_types = _choose_task_types(ruleset, plane, starter, rng)
        if task_types is not None:
            tasks = _make_tasks(ruleset, task_types)
            return RoundSetup(plane, orientation, starter, tasks)

    raise ValueError("No available starter has a line for every task")


def _make_tasks(ruleset: Ruleset,
                task_types: list[TaskType]) -> list[TaskConfig]:
    """Create the round's tasks from their line types."""
    tasks = []
    for task_type in task_types:
        # Until the player can choose how many extra numbers to add, use the
        # fewest the ruleset allows (0 for the complement).
        extra_count = ruleset.allowed_extra_counts(task_type).start
        tasks.append(TaskConfig(task_type, extra_count))
    return tasks


def _shuffle_available_starters(used_starters: Collection[Coord],
                                rng: random.Random) -> list[Coord]:
    """Return every cell that has not been used, in a random order."""
    available_cells = []
    for x in range(CUBE_SIZE):
        for y in range(CUBE_SIZE):
            for z in range(CUBE_SIZE):
                cell = (x, y, z)
                if cell not in used_starters:
                    available_cells.append(cell)

    if not available_cells:
        raise ValueError("Every cell has already been used as a starter")
    rng.shuffle(available_cells)
    return available_cells


def _choose_task_types(ruleset: Ruleset, plane: Plane, starter: Coord,
                       rng: random.Random) -> list[TaskType] | None:
    """Choose a line type for each task in the ruleset's sequence.

    Returns None if a task has no matching line left to use.
    """
    matching_types = _find_matching_types(plane, starter)

    chosen_types = []
    for allowed_kinds in ruleset.task_sequence:
        # Two tasks in a round cannot use the same line, so leave out the
        # line types that earlier tasks already use.
        available_types = []
        for kind in allowed_kinds:
            for task_type in matching_types[kind]:
                if task_type not in chosen_types:
                    available_types.append(task_type)

        if not available_types:
            return None

        preferred_types = _prefer_unused_axes(available_types, chosen_types)
        chosen_types.append(rng.choice(preferred_types))
    return chosen_types


def _prefer_unused_axes(available_types: list[TaskType],
                        chosen_types: list[TaskType]) -> list[TaskType]:
    """Leave out diagonals on the same two axes as an earlier diagonal.

    This is what makes task 6 of the standard ruleset use the plane axis
    that task 5 did not. If it would leave nothing to choose from, all the
    available types are returned instead.
    """
    used_types = []
    for diagonals in _DIAGONALS.values():
        for diagonal in diagonals:
            if diagonal in chosen_types:
                # Both diagonals in this list use the same two axes.
                used_types.extend(diagonals)

    preferred_types = []
    for task_type in available_types:
        if task_type not in used_types:
            preferred_types.append(task_type)

    if not preferred_types:
        return available_types
    return preferred_types


def _find_matching_types(plane: Plane,
                         starter: Coord) -> dict[TaskKind, list[TaskType]]:
    """Find every line type that matches each kind of task in this round."""
    axis_a, axis_b = plane.axes
    off_plane_axis = plane.off_plane_axis

    diagonals_in_plane = _DIAGONALS[plane]

    # The diagonals of the other two planes all use the off-plane axis.
    diagonals_out_of_plane = []
    for other_plane in Plane:
        if other_plane is not plane:
            diagonals_out_of_plane.extend(_DIAGONALS[other_plane])

    return {
        TaskKind.COMPLEMENT: [TaskType.COMPLEMENT],
        TaskKind.HALF_ORTHOGONAL_IN_PLANE: [_HALF_ORTHOGONALS[axis_a],
                                            _HALF_ORTHOGONALS[axis_b]],
        TaskKind.HALF_ORTHOGONAL_OUT_OF_PLANE:
            [_HALF_ORTHOGONALS[off_plane_axis]],
        TaskKind.ORTHOGONAL_IN_PLANE: [_ORTHOGONALS[axis_a],
                                       _ORTHOGONALS[axis_b]],
        TaskKind.ORTHOGONAL_OUT_OF_PLANE: [_ORTHOGONALS[off_plane_axis]],
        TaskKind.CONTINUOUS_DIAGONAL_IN_PLANE:
            _find_continuous_types(diagonals_in_plane, starter),
        TaskKind.SPLIT_DIAGONAL_IN_PLANE:
            _find_split_types(diagonals_in_plane, starter),
        TaskKind.CONTINUOUS_DIAGONAL_OUT_OF_PLANE:
            _find_continuous_types(diagonals_out_of_plane, starter),
        TaskKind.SPLIT_DIAGONAL_OUT_OF_PLANE:
            _find_split_types(diagonals_out_of_plane, starter),
        TaskKind.CONTINUOUS_TRIAGONAL:
            _find_continuous_types(_TRIAGONALS, starter),
        TaskKind.SPLIT_TRIAGONAL: _find_split_types(_TRIAGONALS, starter),
    }


def _find_continuous_types(task_types: list[TaskType],
                           starter: Coord) -> list[TaskType]:
    """Return the given line types that stay inside the cube.

    Most starters are not on a continuous diagonal or triagonal, so this is
    often empty.
    """
    solver = TaskSolver(starter)

    continuous_types = []
    for task_type in task_types:
        if solver.is_continuous(task_type):
            continuous_types.append(task_type)
    return continuous_types


def _find_split_types(task_types: list[TaskType],
                      starter: Coord) -> list[TaskType]:
    """Return the given line types that wrap around the cube.

    At most one of the two diagonals on the same axes is continuous, and at
    most one of the four triagonals, so there is always a split one.
    """
    solver = TaskSolver(starter)

    split_types = []
    for task_type in task_types:
        if not solver.is_continuous(task_type):
            split_types.append(task_type)
    return split_types
