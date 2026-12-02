from dataclasses import dataclass
from enum import Enum
from time import perf_counter

from model.board import Board, validate_board_shape_and_values
from model.constraints import Cell, has_conflicts

from .backtracking import legal_candidates, order_domain_values, select_unassigned_var
from .csp import Arc
from .csp_solver import solve_pure_ac3, solve_with_ac3
from .trace import (
    ROOT_BRANCH,
    ArcCheckEntry,
    Backtracked,
    BoardSnapshot,
    CandidatesRemoved,
    ContradictionFound,
    DigitForced,
    DomainsSnapshot,
    GuessMade,
    SolveFinished,
    SolveStarted,
    SolveStatus,
    TraceEvent,
)
from .trace_view import cell_label, describe_event, format_arc, format_domain

OriginsSnapshot = tuple[tuple[str, ...], ...]


class SolverAlgorithm(Enum):
    """Supported Sudoku solving algorithms for GUI execution and benchmarking."""

    AC3_MAC = "AC-3 + Backtracking (MAC)"
    PURE_AC3 = "Pure AC-3"
    BACKTRACKING_ONLY = "Backtracking Only (MRV + LCV)"


@dataclass(frozen=True)
class SolveMetrics:
    """Quantitative metrics collected from a single Sudoku solver run."""

    algorithm: SolverAlgorithm
    solved: bool
    elapsed_ms: float
    initial_clues: int
    filled_cells: int
    arcs_checked: int | None
    effective_revisions: int
    candidates_removed_count: int
    forced_digits: int
    guesses_made: int
    backtracks: int
    contradictions: int
    unchanged_arcs_omitted: int = 0


@dataclass(frozen=True)
class TimelineStep:
    """Immutable state snapshot at one chronological step for O(1) GUI time-travel."""

    index: int
    kind: str  # start | arc_no_change | arc_revised | forced | guess | contradiction | backtrack | finished
    branch_id: int
    parent_branch_id: int | None
    title: str
    detail: str
    board: BoardSnapshot
    domains: DomainsSnapshot
    origins: OriginsSnapshot
    active_arc: Arc | None = None
    focus_cell: Cell | None = None
    added_arcs: tuple[Arc, ...] = ()
    arc_entry: ArcCheckEntry | None = None
    trace_event: TraceEvent | None = None


@dataclass(frozen=True)
class SolveDiagnostics:
    """Complete result bundle of a solver execution: solution, logs, tree events, timeline, and metrics."""

    algorithm: SolverAlgorithm
    initial_board: BoardSnapshot
    solution: Board | None
    partial_board: Board
    events: tuple[TraceEvent, ...]
    arc_log: tuple[ArcCheckEntry, ...]
    timeline: tuple[TimelineStep, ...]
    metrics: SolveMetrics


def _initial_domains_snapshot(board: BoardSnapshot) -> DomainsSnapshot:
    full = (1, 2, 3, 4, 5, 6, 7, 8, 9)
    return tuple(
        tuple((digit,) if digit != 0 else full for digit in row)
        for row in board
    )


def _initial_origins_snapshot(board: BoardSnapshot) -> OriginsSnapshot:
    return tuple(
        tuple("given" if digit != 0 else "" for digit in row)
        for row in board
    )


def _update_grid_cell(grid: tuple[tuple, ...], cell: Cell, value: object) -> tuple[tuple, ...]:
    row, col = cell
    old_row = grid[row]
    new_row = old_row[:col] + (value,) + old_row[col + 1 :]
    return grid[:row] + (new_row,) + grid[row + 1 :]


class _TimelineRecorder:
    """Synchronizes TraceEvents and ArcCheckEntries into unified immutable TimelineSteps."""

    def __init__(self, *, max_unchanged_arcs: int = 30_000) -> None:
        self.events: list[TraceEvent] = []
        self.arc_log: list[ArcCheckEntry] = []
        self.timeline: list[TimelineStep] = []
        self.total_arcs_checked: int = 0
        self.unchanged_arcs_omitted: int = 0
        self._max_unchanged_arcs = max_unchanged_arcs
        self._unchanged_recorded: int = 0

        self._board: BoardSnapshot = ()
        self._domains: DomainsSnapshot = ()
        self._origins: OriginsSnapshot = ()
        self._branch_parents: dict[int, int] = {}
        self._saved_states: dict[int, tuple[BoardSnapshot, DomainsSnapshot, OriginsSnapshot]] = {}

        # Buffered events generated during revise() before ArcCheckEntry is emitted
        self._pending_removal: CandidatesRemoved | None = None
        self._pending_forced: DigitForced | None = None

    def on_event(self, event: TraceEvent) -> None:
        self.events.append(event)

        if isinstance(event, SolveStarted):
            self._board = event.board
            self._domains = _initial_domains_snapshot(event.board)
            self._origins = _initial_origins_snapshot(event.board)
            self._append_step(
                kind="start",
                branch_id=ROOT_BRANCH,
                parent_branch_id=None,
                title="Initial Puzzle Loaded",
                detail="Initialized 81 variables: givens fixed to singleton domains, blanks set to {1..9}.",
                trace_event=event,
            )

        elif isinstance(event, CandidatesRemoved):
            self._flush_pending_without_arc_log()
            # Buffer until on_arc_log delivers the full ArcCheckEntry with added_arcs
            self._pending_removal = event

        elif isinstance(event, DigitForced):
            self._pending_forced = event

        elif isinstance(event, ContradictionFound):
            # Flush any pending removal that lacked an arc_log (e.g. pre-existing empty domain)
            self._flush_pending_without_arc_log()
            self._append_step(
                kind="contradiction",
                branch_id=event.branch_id,
                parent_branch_id=self._branch_parents.get(event.branch_id),
                title=f"Contradiction at {cell_label(event.cell)}",
                detail=f"Variable {cell_label(event.cell)} has an empty domain {{}} — branch {event.branch_id} fails.",
                focus_cell=event.cell,
                trace_event=event,
            )

        elif isinstance(event, GuessMade):
            self._flush_pending_without_arc_log()
            self._branch_parents[event.branch_id] = event.parent_branch_id
            self._saved_states[event.branch_id] = (self._board, self._domains, self._origins)
            self._board = _update_grid_cell(self._board, event.cell, event.digit)
            self._domains = _update_grid_cell(self._domains, event.cell, (event.digit,))
            self._origins = _update_grid_cell(self._origins, event.cell, "guess")
            self._append_step(
                kind="guess",
                branch_id=event.branch_id,
                parent_branch_id=event.parent_branch_id,
                title=f"Guess {cell_label(event.cell)} = {event.digit} (Branch {event.branch_id})",
                detail=(
                    f"MRV selected {cell_label(event.cell)}; LCV chose candidate {event.digit} "
                    f"(spawned branch {event.branch_id} from branch {event.parent_branch_id})."
                ),
                focus_cell=event.cell,
                trace_event=event,
            )

        elif isinstance(event, Backtracked):
            self._flush_pending_without_arc_log()
            parent_id = self._branch_parents.get(event.branch_id, ROOT_BRANCH)
            if event.branch_id in self._saved_states:
                self._board, self._domains, self._origins = self._saved_states.pop(event.branch_id)
            self._append_step(
                kind="backtrack",
                branch_id=event.branch_id,
                parent_branch_id=parent_id,
                title=f"Backtrack from Branch {event.branch_id}",
                detail=f"Restored board and candidate domains to parent branch {parent_id}.",
                trace_event=event,
            )

        elif isinstance(event, SolveFinished):
            self._flush_pending_without_arc_log()
            if event.solution is not None:
                self._board = event.solution
                self._domains = tuple(
                    tuple((digit,) for digit in row) for row in event.solution
                )
                title = "Puzzle Solved"
                detail = f"All 81 variables assigned consistently (completed on branch {event.branch_id})."
            elif event.status is SolveStatus.STALLED:
                title = describe_event(event)
                detail = "All remaining arcs are consistent, and some cells still have multiple candidates."
            elif event.status is SolveStatus.CONTRADICTION:
                title = describe_event(event)
                detail = "A cell ran out of candidates during propagation."
            else:
                title = "Search Ended Without Complete Solution"
                detail = "No further inferences or valid assignments available."
            self._append_step(
                kind="finished",
                branch_id=event.branch_id,
                parent_branch_id=self._branch_parents.get(event.branch_id),
                title=title,
                detail=detail,
                trace_event=event,
            )

    def on_arc_log(self, entry: ArcCheckEntry) -> None:
        self.total_arcs_checked += 1
        source, target = entry.arc
        src_lbl = cell_label(source)
        tgt_lbl = cell_label(target)

        if not entry.changed:
            if self._unchanged_recorded >= self._max_unchanged_arcs:
                self.unchanged_arcs_omitted += 1
                return
            self._unchanged_recorded += 1
            self.arc_log.append(entry)
            self._append_step(
                kind="arc_no_change",
                branch_id=entry.branch_id,
                parent_branch_id=self._branch_parents.get(entry.branch_id),
                title=f"Check {format_arc(entry.arc)} — No Change",
                detail=(
                    f"{src_lbl} domain {format_domain(entry.source_after)} is already consistent "
                    f"with {tgt_lbl}={format_domain(entry.target_domain)}. Added arcs: none."
                ),
                active_arc=entry.arc,
                focus_cell=source,
                added_arcs=(),
                arc_entry=entry,
            )
            return

        self.arc_log.append(entry)

        # Domain of source changed: pair with the buffered CandidatesRemoved event
        removal_event = self._pending_removal
        self._pending_removal = None
        forced_event = self._pending_forced
        self._pending_forced = None

        self._domains = _update_grid_cell(self._domains, source, entry.source_after)
        if not entry.source_after:
            added_preview = "none (propagation stopped because the source domain is empty)"
        elif entry.added_arcs:
            added_preview = ", ".join(format_arc(arc) for arc in entry.added_arcs[:5])
            if len(entry.added_arcs) > 5:
                added_preview += f" (+{len(entry.added_arcs) - 5} more)"
        else:
            added_preview = "none (already queued)"
        self._append_step(
            kind="arc_revised",
            branch_id=entry.branch_id,
            parent_branch_id=self._branch_parents.get(entry.branch_id),
            title=f"Revise {format_arc(entry.arc)}: remove {format_domain(entry.removed)} from {src_lbl}",
            detail=(
                f"{src_lbl}: {format_domain(entry.source_before)} -> {format_domain(entry.source_after)} "
                f"(checked against {tgt_lbl}={format_domain(entry.target_domain)}). "
                f"Enqueued {len(entry.added_arcs)} arc(s): {added_preview}"
            ),
            active_arc=entry.arc,
            focus_cell=source,
            added_arcs=entry.added_arcs,
            arc_entry=entry,
            trace_event=removal_event,
        )

        if forced_event is not None:
            self._board = _update_grid_cell(self._board, forced_event.cell, forced_event.digit)
            self._origins = _update_grid_cell(self._origins, forced_event.cell, "forced")
            self._append_step(
                kind="forced",
                branch_id=forced_event.branch_id,
                parent_branch_id=self._branch_parents.get(forced_event.branch_id),
                title=f"Singleton Forced: {cell_label(forced_event.cell)} = {forced_event.digit}",
                detail=(
                    f"AC-3 reduced {cell_label(forced_event.cell)} to singleton {{{forced_event.digit}}}; "
                    f"updated Sudoku grid cell to {forced_event.digit}."
                ),
                active_arc=entry.arc,
                focus_cell=forced_event.cell,
                added_arcs=entry.added_arcs,
                arc_entry=entry,
                trace_event=forced_event,
            )

    def _flush_pending_without_arc_log(self) -> None:
        if self._pending_removal is not None:
            ev = self._pending_removal
            self._pending_removal = None
            source, _ = ev.arc
            self._domains = _update_grid_cell(self._domains, source, ev.remaining)
            self._append_step(
                kind="arc_revised",
                branch_id=ev.branch_id,
                parent_branch_id=self._branch_parents.get(ev.branch_id),
                title=describe_event(ev),
                detail=describe_event(ev),
                active_arc=ev.arc,
                focus_cell=source,
                trace_event=ev,
            )
        if self._pending_forced is not None:
            fev = self._pending_forced
            self._pending_forced = None
            self._board = _update_grid_cell(self._board, fev.cell, fev.digit)
            self._origins = _update_grid_cell(self._origins, fev.cell, "forced")
            self._append_step(
                kind="forced",
                branch_id=fev.branch_id,
                parent_branch_id=self._branch_parents.get(fev.branch_id),
                title=describe_event(fev),
                detail=describe_event(fev),
                focus_cell=fev.cell,
                trace_event=fev,
            )

    def _append_step(
        self,
        *,
        kind: str,
        branch_id: int,
        parent_branch_id: int | None,
        title: str,
        detail: str,
        active_arc: Arc | None = None,
        focus_cell: Cell | None = None,
        added_arcs: tuple[Arc, ...] = (),
        arc_entry: ArcCheckEntry | None = None,
        trace_event: TraceEvent | None = None,
    ) -> None:
        self.timeline.append(
            TimelineStep(
                index=len(self.timeline),
                kind=kind,
                branch_id=branch_id,
                parent_branch_id=parent_branch_id,
                title=title,
                detail=detail,
                board=self._board,
                domains=self._domains,
                origins=self._origins,
                active_arc=active_arc,
                focus_cell=focus_cell,
                added_arcs=added_arcs,
                arc_entry=arc_entry,
                trace_event=trace_event,
            )
        )


def _solve_backtracking_with_trace(board: Board, emit) -> Board | None:
    """Run MRV + LCV backtracking while emitting TraceEvents for tree/playback comparison."""
    working = [row.copy() for row in board]
    emit(SolveStarted(tuple(map(tuple, working))))
    next_branch = 0

    def backtrack(parent_branch: int) -> tuple[bool, int]:
        nonlocal next_branch
        selection = select_unassigned_var(working)
        if selection is None:
            return True, parent_branch

        (row, col), candidates = selection
        if not candidates:
            emit(ContradictionFound(parent_branch, (row, col)))
            return False, parent_branch

        for digit in order_domain_values(working, (row, col), candidates):
            next_branch += 1
            my_branch = next_branch
            working[row][col] = digit
            emit(GuessMade(my_branch, parent_branch, (row, col), digit))
            solved, winning_branch = backtrack(my_branch)
            if solved:
                return True, winning_branch
            working[row][col] = 0
            emit(Backtracked(my_branch))

        return False, parent_branch

    solved, final_branch = backtrack(ROOT_BRANCH)
    if solved:
        emit(SolveFinished(final_branch, tuple(map(tuple, working))))
        return working
    emit(SolveFinished(ROOT_BRANCH, None))
    return None


def run_solver_with_diagnostics(
    board: Board,
    algorithm: SolverAlgorithm = SolverAlgorithm.AC3_MAC,
    *,
    record_all_arcs: bool = True,
) -> SolveDiagnostics:
    """Run a solver and record its timeline and metrics.

    With record_all_arcs enabled, all arc checks are counted and excess
    unchanged checks are omitted from the detailed log. With it disabled,
    AC-3 arc counts are unavailable.
    """
    if not validate_board_shape_and_values(board):
        raise ValueError("Board must be a valid 9x9 integer grid with digits 0..9.")
    if algorithm is SolverAlgorithm.BACKTRACKING_ONLY and has_conflicts(board):
        raise ValueError("Board contains conflicting givens.")

    initial_snapshot: BoardSnapshot = tuple(map(tuple, board))
    initial_clues = sum(digit != 0 for row in board for digit in row)

    # First measure pure algorithmic runtime without trace object allocation overhead,
    # OR if fast (<20ms) measure clean execution time directly so benchmarks are fair.
    clean_copy = [row.copy() for row in board]
    t0 = perf_counter()
    if algorithm is SolverAlgorithm.AC3_MAC:
        solve_with_ac3(clean_copy)
    elif algorithm is SolverAlgorithm.PURE_AC3:
        solve_pure_ac3(clean_copy)
    else:
        from .backtracking import backtracking_search

        backtracking_search(clean_copy)
    elapsed_ms = (perf_counter() - t0) * 1000.0

    # Second pass records rich events, TA arc-consistency log, and immutable replay frames
    recorder = _TimelineRecorder()
    arc_sink = recorder.on_arc_log if record_all_arcs else None

    if algorithm is SolverAlgorithm.AC3_MAC:
        solution = solve_with_ac3(board, emit=recorder.on_event, arc_log=arc_sink)
        partial_board = (
            [list(row) for row in solution]
            if solution is not None
            else [list(row) for row in recorder.timeline[-1].board]
        )
    elif algorithm is SolverAlgorithm.PURE_AC3:
        result = solve_pure_ac3(board, emit=recorder.on_event, arc_log=arc_sink)
        partial_board = result.board if result.board is not None else [row.copy() for row in board]
        solution = result.board if result.status is SolveStatus.SOLVED else None
    else:
        solution = _solve_backtracking_with_trace(board, recorder.on_event)
        partial_board = (
            [list(row) for row in solution]
            if solution is not None
            else [row.copy() for row in board]
        )

    arcs_checked = (
        recorder.total_arcs_checked
        if record_all_arcs or algorithm is SolverAlgorithm.BACKTRACKING_ONLY
        else None
    )
    effective_revisions = sum(
        1 for ev in recorder.events if isinstance(ev, CandidatesRemoved)
    )
    candidates_removed_count = sum(
        len(ev.removed) for ev in recorder.events if isinstance(ev, CandidatesRemoved)
    )
    forced_digits = sum(1 for ev in recorder.events if isinstance(ev, DigitForced))
    guesses_made = sum(1 for ev in recorder.events if isinstance(ev, GuessMade))
    backtracks = sum(1 for ev in recorder.events if isinstance(ev, Backtracked))
    contradictions = sum(1 for ev in recorder.events if isinstance(ev, ContradictionFound))
    filled_cells = sum(digit != 0 for row in partial_board for digit in row)

    metrics = SolveMetrics(
        algorithm=algorithm,
        solved=solution is not None,
        elapsed_ms=elapsed_ms,
        initial_clues=initial_clues,
        filled_cells=filled_cells,
        arcs_checked=arcs_checked,
        effective_revisions=effective_revisions,
        candidates_removed_count=candidates_removed_count,
        forced_digits=forced_digits,
        guesses_made=guesses_made,
        backtracks=backtracks,
        contradictions=contradictions,
        unchanged_arcs_omitted=recorder.unchanged_arcs_omitted,
    )

    return SolveDiagnostics(
        algorithm=algorithm,
        initial_board=initial_snapshot,
        solution=solution,
        partial_board=partial_board,
        events=tuple(recorder.events),
        arc_log=tuple(recorder.arc_log),
        timeline=tuple(recorder.timeline),
        metrics=metrics,
    )
