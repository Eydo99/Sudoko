from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from model.constraints import Cell

from .trace import (
    ROOT_BRANCH,
    Backtracked,
    BoardSnapshot,
    CandidatesRemoved,
    ContradictionFound,
    DigitForced,
    GuessMade,
    SolveFinished,
    SolveStarted,
    TraceEvent,
)


@dataclass(frozen=True)
class ReplayFrame:
    event: TraceEvent
    board: BoardSnapshot


#Describe one solving step using one-based row and column numbers.
def describe_event(event: TraceEvent) -> str:
    match event:
        case SolveStarted():
            return f"Initial puzzle (branch {ROOT_BRANCH})"
        case CandidatesRemoved():
            source, target = event.arc
            removed = ", ".join(map(str, event.removed))
            remaining = ", ".join(map(str, event.remaining)) or "none"
            return (
                f"Remove {removed} from {_cell_label(source)} after checking "
                f"{_cell_label(target)} (remaining: {remaining})"
            )
        case DigitForced():
            return f"Force {_cell_label(event.cell)} = {event.digit}"
        case GuessMade():
            return f"Guess {_cell_label(event.cell)} = {event.digit} (branch {event.branch_id})"
        case ContradictionFound():
            return f"Contradiction: {_cell_label(event.cell)} has no candidates"
        case Backtracked():
            return f"Backtrack from branch {event.branch_id}"
        case SolveFinished():
            if event.solution is not None:
                return "Solved"
            return "No solution"

# Render the chronological events as an indented search tree.
def format_trace_tree(events: Iterable[TraceEvent]) -> str:
    depths = {ROOT_BRANCH: 0}
    lines: list[str] = []
    for event in events:
        if isinstance(event, SolveStarted):
            depth = 0
        elif isinstance(event, GuessMade):
            depth = depths[event.parent_branch_id] + 1
            depths[event.branch_id] = depth
        else:
            depth = depths[event.branch_id] + 1
        lines.append(f"{'  ' * depth}{describe_event(event)}")

    return "\n".join(lines)

#Yield an immutable board snapshot at each event for GUI playback.
def iter_trace_frames(events: Iterable[TraceEvent]) -> Iterator[ReplayFrame]:
    steps = iter(events)
    start = next(steps, None)
    if start is None:
        return
    if not isinstance(start, SolveStarted):
        raise ValueError("A replay must start with the initial board.")

    board = start.board
    parent_boards: dict[int, BoardSnapshot] = {}
    yield ReplayFrame(start, board)

    for event in steps:
        if isinstance(event, GuessMade):
            parent_boards[event.branch_id] = board
            board = _place_digit(board, event.cell, event.digit)
        elif isinstance(event, DigitForced):
            board = _place_digit(board, event.cell, event.digit)
        elif isinstance(event, Backtracked):
            board = parent_boards.pop(event.branch_id)
        yield ReplayFrame(event, board)


def _cell_label(cell: Cell) -> str:
    row, col = cell
    return f"R{row + 1}C{col + 1}"


def _place_digit(board: BoardSnapshot, cell: Cell, digit: int) -> BoardSnapshot:
    row, col = cell
    previous_row = board[row]
    updated_row = previous_row[:col] + (digit,) + previous_row[col + 1:]
    return board[:row] + (updated_row,) + board[row + 1:]
