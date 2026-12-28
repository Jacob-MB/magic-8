"""Round Generation Module: chooses the setup of a round at random.

A setup is everything that makes one round different from another: the
continuous plane, the cube's orientation, the starter, and the line type of
each task. How these are chosen is this module's secret. The rest of the
game only calls generate_round and reads the RoundSetup it returns.
"""

import random
from collections.abc import Collection
from dataclasses import dataclass

from magic8.lines import X_AXIS, Y_AXIS, Z_AXIS, Coord, Plane, TaskSolver
from magic8.ruleset import CUBE_SIZE, STANDARD_RULESET, Ruleset, TaskType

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
        ValueError: If every cell is in used_starters, or the ruleset asks
            for fewer than one task or more than the eight defined here.
    """
    if rng is None:
        rng = random.Random()

    plane = rng.choice(list(Plane))
    orientation = rng.randrange(ORIENTATION_COUNT)
    starter = _choose_starter(used_starters, rng)

    task_types = _choose_task_types(plane, starter, rng)
    task_count = ruleset.tasks_per_round
    if task_count < 1 or task_count > len(task_types):
        raise ValueError(f"A round can have 1 to {len(task_types)} tasks, "
                         f"but the ruleset asks for {task_count}")

    # A shorter round keeps the first tasks, which are the easiest.
    tasks = []
    for task_type in task_types[:task_count]:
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


def _choose_task_types(plane: Plane, starter: Coord,
                       rng: random.Random) -> list[TaskType]:
    """Choose the line type of all eight possible tasks, in order."""
    # Tasks 5 and 6 each use a different axis of the plane, so put the two
    # axes in a random order and give one to each task.
    first_axis, second_axis = rng.sample(plane.axes, 2)
    off_plane_axis = plane.off_plane_axis

    # Task 8 must differ from task 7, so choose task 7 first.
    task_7 = rng.choice(_TRIAGONALS)

    return [
        # Task 1: the starter's complement.
        TaskType.COMPLEMENT,
        # Task 2: half-orthogonal on either axis of the plane.
        _HALF_ORTHOGONALS[rng.choice(plane.axes)],
        # Task 3: orthogonal on the axis not in the plane.
        _ORTHOGONALS[off_plane_axis],
        # Task 4: diagonal using both axes of the plane.
        rng.choice(_DIAGONALS[plane]),
        # Task 5: diagonal using one plane axis and the off-plane axis.
        _choose_diagonal(first_axis, off_plane_axis, rng),
        # Task 6: diagonal using the other plane axis and the off-plane axis.
        _choose_diagonal(second_axis, off_plane_axis, rng),
        # Task 7: any triagonal.
        task_7,
        # Task 8: a split triagonal different from task 7.
        _choose_split_triagonal(starter, task_7, rng),
    ]


def _choose_diagonal(axis_a: int, axis_b: int,
                     rng: random.Random) -> TaskType:
    """Choose one of the two diagonals that use both of the given axes."""
    # Plane lists its axes in increasing order, so sort them to match.
    axes = (min(axis_a, axis_b), max(axis_a, axis_b))
    return rng.choice(_DIAGONALS[Plane(axes)])


def _choose_split_triagonal(starter: Coord, excluded: TaskType,
                            rng: random.Random) -> TaskType:
    """Choose a triagonal that wraps around the cube and is not excluded.

    There is always one to choose: at most one of the four triagonals
    through a cell is continuous, so at least two are left after leaving
    out the excluded one.
    """
    solver = TaskSolver(starter)

    split_triagonals = []
    for task_type in _TRIAGONALS:
        if task_type is excluded:
            continue
        if not solver.is_continuous(task_type):
            split_triagonals.append(task_type)
    return rng.choice(split_triagonals)
