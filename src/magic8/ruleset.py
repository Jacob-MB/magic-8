"""Ruleset Module: the rules of a gameplay round.

This module holds the rules from Dr. Rapoport's game. A Ruleset object
holds the rules that a round follows: the number base the player works in,
the tasks and their order, the magic sums each kind of line adds up to, and
how many extra numbers a task may add.
Each Round is given a Ruleset, so different rounds (for example, future
game modes) can follow different rules. STANDARD_RULESET holds the rules
of the main game.

A ruleset describes each task with a TaskKind (e.g. any triagonal). When a
round is generated, round_generator.py chooses a TaskType, which is one
exact line type, to match each kind.

The task kinds, line types and cube size are the same for every ruleset and
are kept as module-level definitions.

All values are plain integers. The ruleset decides which number base the
player sees; number_base.py does the conversion to and from that base.
"""

from dataclasses import dataclass
from enum import Enum

# Number of cells along each edge of the cube.
CUBE_SIZE = 8


class TaskType(Enum):
    """Line types that a task can ask the player to complete.

    SAME / DIFF describe whether two axes change in the same direction
    (both increase) or in different directions (one increases while the
    other decreases) along the line. See lines.py for the coordinate
    convention.
    """

    # Task 1
    COMPLEMENT = 1

    # Task 2: the half of the line that holds the starter (the lower or
    # upper half of that axis), which always reaches an outer edge.
    HALF_ORTHOGONAL_X = 2
    HALF_ORTHOGONAL_Y = 3
    HALF_ORTHOGONAL_Z = 4

    # Task 3
    ORTHOGONAL_X = 5
    ORTHOGONAL_Y = 6
    ORTHOGONAL_Z = 7

    # Tasks 4, 5 and 6. Continuous vs. split is a matter of where the line
    # sits in the cube, not a different line: see TaskSolver.is_continuous.
    DIAGONAL_XY_SAME = 8
    DIAGONAL_XY_DIFF = 9
    DIAGONAL_XZ_SAME = 10
    DIAGONAL_XZ_DIFF = 11
    DIAGONAL_YZ_SAME = 12
    DIAGONAL_YZ_DIFF = 13

    # Tasks 7 and 8. A triagonal direction is a sign vector (+-1, +-1, +-1)
    # up to negation, so exactly these four pass through any cell.
    TRIAGONAL_XYZ_SAME = 14
    TRIAGONAL_XY_SAME_Z_DIFF = 15
    TRIAGONAL_XZ_SAME_Y_DIFF = 16
    TRIAGONAL_YZ_SAME_X_DIFF = 17


HALF_LINE_TYPES = (
    TaskType.HALF_ORTHOGONAL_X,
    TaskType.HALF_ORTHOGONAL_Y,
    TaskType.HALF_ORTHOGONAL_Z,
)


class TaskKind(Enum):
    """The kinds of line a ruleset can ask for in a task.

    "The plane" is the round's continuous plane, and "the off-plane axis" is
    the axis not in it. Unless a kind says split, its line may be continuous
    or split.
    """

    # The starter's complement.
    COMPLEMENT = 1

    # Half-orthogonal on either axis of the plane.
    HALF_ORTHOGONAL_IN_PLANE = 2

    # Orthogonal on the off-plane axis.
    ORTHOGONAL_OFF_PLANE = 3

    # Diagonal using both axes of the plane.
    DIAGONAL_IN_PLANE = 4

    # Diagonals using one axis of the plane and the off-plane axis. Which
    # plane axis is first is random in each round, and the second is always
    # the other one.
    DIAGONAL_FIRST_PLANE_AXIS = 5
    DIAGONAL_SECOND_PLANE_AXIS = 6

    # Any triagonal.
    TRIAGONAL = 7

    # A triagonal that wraps around the cube.
    SPLIT_TRIAGONAL = 8


@dataclass(frozen=True)
class Ruleset:
    """The rules a round follows. A ruleset cannot be changed once created.

    Attributes:
        number_base: The base numbers are shown to and entered by the
            player in.
        task_sequence: The kind of line each task asks for, in order. Tasks
            in the same round never use the same line, even if they are the
            same kind.
        complement_sum: What a cell and its complement add up to.
        half_line_sum: What the cells of a half-line add up to.
        full_line_sum: What the cells of a full line add up to.
        half_line_extra_counts: How many extra numbers a half-line task
            may add.
        full_line_extra_counts: How many extra numbers a full-line task
            may add.
    """

    number_base: int
    task_sequence: tuple[TaskKind, ...]
    complement_sum: int
    half_line_sum: int
    full_line_sum: int
    half_line_extra_counts: range
    full_line_extra_counts: range

    @property
    def tasks_per_round(self) -> int:
        """The number of tasks in a round."""
        return len(self.task_sequence)

    def line_sum(self, task_type: TaskType) -> int:
        """Return the magic sum that the starter and a task's cells add up to.

        This is also the number the player subtracts from in the task.
        """
        if task_type is TaskType.COMPLEMENT:
            return self.complement_sum
        if task_type in HALF_LINE_TYPES:
            return self.half_line_sum
        return self.full_line_sum

    def has_addition_step(self, task_type: TaskType) -> bool:
        """Return True if the player adds numbers before subtracting.

        The complement task goes straight to subtraction, since the player
        subtracts the starter alone from the complement sum.
        """
        return task_type is not TaskType.COMPLEMENT

    def allowed_extra_counts(self, task_type: TaskType) -> range:
        """Return how many extra numbers the player may add in a task.

        The limit depends on the kind of line (FR_ChooseExtra). The
        complement task has no addition step, so it always allows 0.
        """
        if task_type is TaskType.COMPLEMENT:
            return range(0, 1)
        if task_type in HALF_LINE_TYPES:
            return self.half_line_extra_counts
        return self.full_line_extra_counts


# The rules of the main game. Each extra-count limit leaves at least one of
# the line's numbers for the player to find through the subtraction.
STANDARD_RULESET = Ruleset(
    number_base=8,                  # Octal
    task_sequence=(
        TaskKind.COMPLEMENT,
        TaskKind.HALF_ORTHOGONAL_IN_PLANE,
        TaskKind.ORTHOGONAL_OFF_PLANE,
        TaskKind.DIAGONAL_IN_PLANE,
        TaskKind.DIAGONAL_FIRST_PLANE_AXIS,
        TaskKind.DIAGONAL_SECOND_PLANE_AXIS,
        TaskKind.TRIAGONAL,
        TaskKind.SPLIT_TRIAGONAL,
    ),
    complement_sum=0o1001,          # 513 in decimal
    half_line_sum=0o2002,           # 1026 in decimal
    full_line_sum=0o4004,           # 2052 in decimal
    half_line_extra_counts=range(1, 3),  # 1 to 2 (3 other cells)
    full_line_extra_counts=range(1, 6),  # 1 to 5 (7 other cells)
)
