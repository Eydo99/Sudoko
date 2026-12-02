from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto

from model.constraints import Cell

from .csp import Arc

#snapshot of the board
BoardSnapshot = tuple[tuple[int, ...], ...]

ROOT_BRANCH = 0


#The starting board,including its givens and blank cells.
@dataclass(frozen=True)
class SolveStarted:
    board: BoardSnapshot


#Which directed arc caused a change,which digits were removed from the source cell,and which digits remain.
@dataclass(frozen=True)
class CandidatesRemoved:
    branch_id: int
    arc: Arc
    removed: tuple[int, ...]
    remaining: tuple[int, ...]


#A cell was reduced to one candidate by AC-3.That digit must be used in the current branch.
@dataclass(frozen=True)
class DigitForced:
    branch_id: int
    cell: Cell
    digit: int


#The solver chose a digit for a cell that still had multiple candidates.It records both the new branch ID and its parent’s ID.
@dataclass(frozen=True)
class GuessMade:
    branch_id: int
    parent_branch_id: int
    cell: Cell
    digit: int


#A cell ran out of candidates,so the current branch cannot lead to a solution.
@dataclass(frozen=True)
class ContradictionFound:
    branch_id: int
    cell: Cell

#The solver abandoned a failed guess and returned to its parent to try another digit.
@dataclass(frozen=True)
class Backtracked:
    branch_id: int


class SolveStatus(Enum):
    SOLVED = auto()
    STALLED = auto()
    CONTRADICTION = auto()
    INVALID_INPUT = auto()


#The final result,with the completed board if the solver succeeded or None if it found no solution.
@dataclass(frozen=True)
class SolveFinished:
    branch_id: int
    solution: BoardSnapshot | None
    status: SolveStatus | None = None


#trace event can be a value can be an instance of any one of those seven dataclasses.
#TraceEvent tells you what happened during the solve, such as a forced digit or a backtrack.
TraceEvent = (SolveStarted| CandidatesRemoved| DigitForced| GuessMade| ContradictionFound| Backtracked | SolveFinished)


TraceSink = Callable[[TraceEvent], None]


# Immutable 9x9 snapshot of sorted candidate tuples for every cell on the grid.
DomainsSnapshot = tuple[tuple[tuple[int, ...], ...], ...]


# Detailed record of a single AC-3 arc check (Xi, Xj), capturing whether Xi's domain
# changed, its updated domain, and which neighbor arcs (Xk, Xi) were newly queued.
#ArcCheckEntry tells you exactly what AC-3 checked, even when the domains stayed the same.
@dataclass(frozen=True)
class ArcCheckEntry:
    step_index: int
    branch_id: int
    arc: Arc
    source_before: tuple[int, ...]
    target_domain: tuple[int, ...]
    changed: bool
    removed: tuple[int, ...]
    source_after: tuple[int, ...]
    added_arcs: tuple[Arc, ...]
    queue_size_after: int


ArcLogSink = Callable[[ArcCheckEntry], None]
