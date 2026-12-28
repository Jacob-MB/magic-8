"""Round Generation Module: chooses the setup of a round at random.

A setup is everything that makes one round different from another: the
continuous plane, the cube's orientation, the starter, and the line type of
each task. How these are chosen is this module's secret. The rest of the
game only calls generate_round and reads the RoundSetup it returns.

The ruleset decides how many tasks there are and what kind of line each one
asks for. This module chooses the exact line type for each task.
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
            tasks, or a task has no matching line left to use.
    """
    if rng is None:
        rng = random.Random()

    plane = rng.choice(list(Plane))
    orientation = rng.randrange(ORIENTATION_COUNT)
    starter = _choose_starter(used_starters, rng)

    tasks = []
    for task_type in _choose_task_types(ruleset, plane, starter, rng):
        # Until the player can choose how many extra numbers to add, use the
        # fewest the ruleset allows (0 for the complement).
        extra_count = ruleset.allowed_extra_counts(task_type).start
        tasks.append(TaskConfig(task_type, extra_count))

    return RoundSetup(plane, orientation, starter, tasks)


def _choose_starter(used_starters: Collection[Coord],
                    rng: random.Random) -> Coord:
    """Choose any cell in the cube that has not been used."""
    available_cells = []
    for x in range(CUBE_SIZE):
        for y in range(CUBE_SIZE):
            for z in range(CUBE_SIZE):
                cell = (x, y, z)
                if cell not in used_starters:
                    available_cells.append(cell)

    if not available_cells:
        raise ValueError("Every cell has already been used as a starter")
    return rng.choice(available_cells)


def _choose_task_types(ruleset: Ruleset, plane: Plane, starter: Coord,
                       rng: random.Random) -> list[TaskType]:
    """Choose a line type for each task in the ruleset's sequence."""
    if ruleset.tasks_per_round == 0:
        raise ValueError("The ruleset must have at least one task")

    matching_types = _find_matching_types(plane, starter, rng)

    chosen_types = []
    for kind in ruleset.task_sequence:
        # Two tasks in a round cannot use the same line, so leave out the
        # line types that earlier tasks already use.
        available_types = []
        for task_type in matching_types[kind]:
            if task_type not in chosen_types:
                available_types.append(task_type)

        if not available_types:
            raise ValueError(f"No unused line is left for task "
                             f"{len(chosen_types) + 1} ({kind.name})")
        chosen_types.append(rng.choice(available_types))
    return chosen_types


def _find_matching_types(plane: Plane, starter: Coord,
                         rng: random.Random) -> dict[TaskKind, list[TaskType]]:
    """Find every line type that matches each kind of task in this round."""
    axis_a, axis_b = plane.axes
    off_plane_axis = plane.off_plane_axis

    # Put the plane's axes in a random order, so either one can be first.
    first_axis, second_axis = rng.sample(plane.axes, 2)

    return {
        TaskKind.COMPLEMENT: [TaskType.COMPLEMENT],
        TaskKind.HALF_ORTHOGONAL_IN_PLANE: [_HALF_ORTHOGONALS[axis_a],
                                            _HALF_ORTHOGONALS[axis_b]],
        TaskKind.ORTHOGONAL_OFF_PLANE: [_ORTHOGONALS[off_plane_axis]],
        TaskKind.DIAGONAL_IN_PLANE: _DIAGONALS[plane],
        TaskKind.DIAGONAL_FIRST_PLANE_AXIS:
            _find_diagonals(first_axis, off_plane_axis),
        TaskKind.DIAGONAL_SECOND_PLANE_AXIS:
            _find_diagonals(second_axis, off_plane_axis),
        TaskKind.TRIAGONAL: _TRIAGONALS,
        TaskKind.SPLIT_TRIAGONAL: _find_split_triagonals(starter),
    }


def _find_diagonals(axis_a: int, axis_b: int) -> list[TaskType]:
    """Return the two diagonals that use both of the given axes."""
    # Plane lists its axes in increasing order, so sort them to match.
    axes = (min(axis_a, axis_b), max(axis_a, axis_b))
    return _DIAGONALS[Plane(axes)]


def _find_split_triagonals(starter: Coord) -> list[TaskType]:
    """Return the triagonals through the starter that wrap around the cube.

    There are always at least three, because at most one of the four
    triagonals through a cell is continuous.
    """
    solver = TaskSolver(starter)

    split_triagonals = []
    for task_type in _TRIAGONALS:
        if not solver.is_continuous(task_type):
            split_triagonals.append(task_type)
    return split_triagonals
