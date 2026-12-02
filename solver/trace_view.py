from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from model.constraints import Cell

from .csp import Arc
from .trace import (
    ROOT_BRANCH,
    ArcCheckEntry,
    Backtracked,
    BoardSnapshot,
    CandidatesRemoved,
    ContradictionFound,
    DigitForced,
    GuessMade,
    SolveFinished,
    SolveStarted,
    SolveStatus,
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
            if event.status is SolveStatus.STALLED:
                return "AC-3 stalled"
            if event.status is SolveStatus.CONTRADICTION:
                return "AC-3 found a contradiction"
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


# Public helpers for the GUI and TA AC-3 step log formatter
cell_label = _cell_label


def format_arc(arc: Arc) -> str:
    source, target = arc
    return f"({cell_label(source)}, {cell_label(target)})"


def format_domain(candidates: Iterable[int]) -> str:
    items = list(candidates)
    if not items:
        return "{}"
    return "{" + ", ".join(map(str, items)) + "}"


def format_ac3_log(
    entries: Iterable[ArcCheckEntry], *, changed_only: bool = False, unchanged_arcs_omitted: int = 0
) -> str:
    lines: list[str] = []
    if unchanged_arcs_omitted:
        lines.append(f"Omitted {unchanged_arcs_omitted} unchanged arc checks from the detailed log.")

    for entry in entries:
        if changed_only and not entry.changed:
            continue
        source, target = entry.arc
        src_lbl = cell_label(source)
        tgt_lbl = cell_label(target)
        before_str = format_domain(entry.source_before)
        after_str = format_domain(entry.source_after)
        tgt_str = format_domain(entry.target_domain)

        if entry.changed:
            removed_str = format_domain(entry.removed)
            if not entry.source_after:
                added_str = "none (propagation stopped because the source domain is empty)"
            elif entry.added_arcs:
                added_str = ", ".join(format_arc(arc) for arc in entry.added_arcs)
            else:
                added_str = "none (all peer arcs already in queue)"
            lines.append(
                f"[Step {entry.step_index:04d} | Branch {entry.branch_id}] "
                f"Arc ({src_lbl} -> {tgt_lbl}) | Affected: YES (removed {removed_str}) | "
                f"{src_lbl}: {before_str} -> {after_str} (vs {tgt_lbl}={tgt_str}) | "
                f"New Arcs Added ({len(entry.added_arcs)}): {added_str}"
            )
        else:
            lines.append(
                f"[Step {entry.step_index:04d} | Branch {entry.branch_id}] "
                f"Arc ({src_lbl} -> {tgt_lbl}) | Affected: NO  | "
                f"{src_lbl} unchanged: {after_str} (vs {tgt_lbl}={tgt_str}) | "
                f"New Arcs Added (0): none"
            )
    return "\n".join(lines)
