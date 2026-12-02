from dataclasses import dataclass
from enum import Enum, auto

from model.board import Board, empty_board, validate_board_shape_and_values
from model.constraints import PEERS, Cell, conflicting_peers, has_conflicts
from puzzles.validation import PuzzleStatus, validate_puzzle
from solver.ac3 import ac3
from solver.backtracking import select_mrv
from solver.csp import initialize_domains
from solver.csp_solver import solve_with_ac3
from solver.trace_view import cell_label, format_domain


class GameMode(Enum):
    """Three core game modes required by Assignment 2 - Part B (Main + Bonus)."""

    AI_SOLVER = "Mode 1: AI Solver"
    CUSTOM_INPUT = "Mode 2: Custom Board"
    INTERACTIVE_PLAY = "Mode 3: Interactive Play (Bonus)"


class MoveOutcome(Enum):
    """Classification of a player's or editor's cell input."""

    LOCKED_GIVEN = auto()
    CLEARED = auto()
    CONSTRAINT_VIOLATION = auto()
    UNSOLVABLE_MOVE = auto()
    VALID_MOVE = auto()
    PUZZLE_COMPLETED = auto()


@dataclass(frozen=True)
class MoveEvaluation:
    """Detailed feedback returned immediately after a user edits a cell."""

    cell: Cell
    digit: int
    outcome: MoveOutcome
    conflicting_cells: frozenset[Cell]
    message: str


@dataclass(frozen=True)
class HintResult:
    """Smart CSP/AC-3 hint explaining the next logical move to the player."""

    cell: Cell
    digit: int
    candidates: tuple[int, ...]
    forced_by_ac3: bool
    explanation: str


@dataclass(frozen=True)
class _HistoryState:
    board: tuple[tuple[int, ...], ...]
    notes: tuple[tuple[tuple[int, ...], ...], ...]


def _validate_cell(cell: Cell) -> None:
    if (
        not isinstance(cell, tuple)
        or len(cell) != 2
        or any(type(index) is not int or not 0 <= index < 9 for index in cell)
    ):
        raise ValueError("Cell must contain a row and column from 0 to 8.")


class GameSession:
    """State and validation controller for Mode 1, Mode 2, and Mode 3 (Bonus)."""

    def __init__(self, board: Board | None = None, *, mode: GameMode = GameMode.AI_SOLVER) -> None:
        self.mode: GameMode = mode
        self.strict_solvability_check: bool = True
        self.mistakes: int = 0
        self.hints_used: int = 0

        self._initial_board: Board = empty_board()
        self._board: Board = empty_board()
        self._givens: set[Cell] = set()
        self._notes: dict[Cell, set[int]] = {
            (r, c): set() for r in range(9) for c in range(9)
        }
        self._undo_stack: list[_HistoryState] = []
        self._redo_stack: list[_HistoryState] = []

        if board is not None:
            self.load_puzzle(board, lock_givens=(mode is not GameMode.CUSTOM_INPUT))

    @property
    def board(self) -> Board:
        return [row.copy() for row in self._board]

    @property
    def initial_board(self) -> Board:
        return [row.copy() for row in self._initial_board]

    @property
    def givens(self) -> frozenset[Cell]:
        return frozenset(self._givens)

    def cell_value(self, cell: Cell) -> int:
        _validate_cell(cell)
        r, c = cell
        return self._board[r][c]

    def cell_notes(self, cell: Cell) -> frozenset[int]:
        _validate_cell(cell)
        return frozenset(self._notes[cell])

    def is_given(self, cell: Cell) -> bool:
        _validate_cell(cell)
        return cell in self._givens

    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def load_puzzle(self, board: Board, *, lock_givens: bool = True) -> None:
        """Load a 9x9 board as the active puzzle and reset history/counters."""
        if not validate_board_shape_and_values(board):
            raise ValueError("Invalid 9x9 board structure or cell values.")

        self._initial_board = [row.copy() for row in board]
        self._board = [row.copy() for row in board]
        self._givens = (
            {
                (r, c)
                for r in range(9)
                for c in range(9)
                if board[r][c] != 0
            }
            if lock_givens
            else set()
        )
        self._notes = {(r, c): set() for r in range(9) for c in range(9)}
        self._undo_stack.clear()
        self._redo_stack.clear()
        self.mistakes = 0
        self.hints_used = 0

    def reset_to_givens(self) -> None:
        """Clear all player/AI moves while preserving locked givens."""
        self._push_undo()
        self._redo_stack.clear()
        self._board = [row.copy() for row in self._initial_board]
        self._notes = {(r, c): set() for r in range(9) for c in range(9)}

    def clear_all(self) -> None:
        """Reset to a completely blank 9x9 board (useful in Mode 2 Custom Input)."""
        self.load_puzzle(empty_board(), lock_givens=False)

    def lock_current_as_givens(self) -> PuzzleStatus:
        """Validate the custom board in Mode 2 via Backtracking and lock non-zero cells as givens."""
        status = validate_puzzle(self._board)
        if status is PuzzleStatus.SOLVABLE:
            self._initial_board = [row.copy() for row in self._board]
            self._givens = {
                (r, c)
                for r in range(9)
                for c in range(9)
                if self._board[r][c] != 0
            }
            self._undo_stack.clear()
            self._redo_stack.clear()
        return status

    def validate_current_board(self) -> PuzzleStatus:
        """Check structural validity, peer conflicts, and Backtracking solvability."""
        return validate_puzzle(self._board)

    def all_conflicting_cells(self) -> set[Cell]:
        """Return every non-zero cell on the board that currently conflicts with a peer."""
        conflicts: set[Cell] = set()
        for r in range(9):
            for c in range(9):
                digit = self._board[r][c]
                if digit != 0:
                    peers = conflicting_peers(self._board, (r, c), digit)
                    if peers:
                        conflicts.add((r, c))
                        conflicts.update(peers)
        return conflicts

    def unsolvable_user_cells(self) -> set[Cell]:
        """Find individually impossible moves, or a group that has no solution together."""
        if not self.strict_solvability_check or self.mode is not GameMode.INTERACTIVE_PLAY:
            return set()
        if has_conflicts(self._board):
            return set()
        if solve_with_ac3(self._board) is not None:
            return set()

        entries = {
            (row, col): digit
            for row, values in enumerate(self._board)
            for col, digit in enumerate(values)
            if digit != 0 and (row, col) not in self._givens
        }
        if not entries:
            return set()

        # Check which moves are incompatible with the locked givens on their own.
        probe = self.board
        for row, col in entries:
            probe[row][col] = 0
        if solve_with_ac3(probe) is None:
            return set()

        bad_cells: set[Cell] = set()
        for (row, col), digit in entries.items():
            probe[row][col] = digit
            if solve_with_ac3(probe) is None:
                bad_cells.add((row, col))
            probe[row][col] = 0
        if bad_cells:
            return bad_cells

        # Remove entries that can be dropped while the remaining board is still unsolvable.
        probe = self.board
        for (row, col), digit in entries.items():
            probe[row][col] = 0
            if solve_with_ac3(probe) is not None:
                probe[row][col] = digit
        return {(row, col) for row, col in entries if probe[row][col] != 0}

    def place_digit(self, cell: Cell, digit: int) -> MoveEvaluation:
        """Place or clear a digit (0..9) in `cell` and return immediate constraint & correctness feedback."""
        _validate_cell(cell)
        if type(digit) is not int or not 0 <= digit <= 9:
            raise ValueError("Digit must be an integer from 0 to 9.")

        r, c = cell
        if cell in self._givens:
            return MoveEvaluation(
                cell=cell,
                digit=self._board[r][c],
                outcome=MoveOutcome.LOCKED_GIVEN,
                conflicting_cells=frozenset(),
                message=f"{cell_label(cell)} is a fixed puzzle clue and cannot be modified.",
            )

        changed = self._board[r][c] != digit
        if changed:
            self._push_undo()
            self._redo_stack.clear()
            self._board[r][c] = digit

        if digit == 0:
            return MoveEvaluation(
                cell=cell,
                digit=0,
                outcome=MoveOutcome.CLEARED,
                conflicting_cells=frozenset(),
                message=f"Cleared {cell_label(cell)}." if changed else f"{cell_label(cell)} is already blank.",
            )

        # Check direct row, column, and 3x3 box conflicts after placing the digit.
        peers = conflicting_peers(self._board, cell, digit)
        if changed:
            self._notes[cell].clear()

        if peers:
            if changed and self.mode is GameMode.INTERACTIVE_PLAY:
                self.mistakes += 1
            peer_names = ", ".join(cell_label(p) for p in sorted(peers))
            return MoveEvaluation(
                cell=cell,
                digit=digit,
                outcome=MoveOutcome.CONSTRAINT_VIOLATION,
                conflicting_cells=frozenset(peers | {cell}),
                message=(
                    f"Constraint violation! {cell_label(cell)} = {digit} repeats {digit} "
                    f"in peer cell(s): {peer_names}."
                ),
            )

        # In Interactive Play (Bonus), also verify that this digit keeps the puzzle solvable
        board_has_conflicts = has_conflicts(self._board)
        check_solvability = (
            self.mode is GameMode.INTERACTIVE_PLAY
            and self.strict_solvability_check
            and not board_has_conflicts
        )
        if check_solvability and solve_with_ac3(self._board) is None:
            if changed:
                self.mistakes += 1
            return MoveEvaluation(
                cell=cell,
                digit=digit,
                outcome=MoveOutcome.UNSOLVABLE_MOVE,
                conflicting_cells=frozenset({cell}),
                message="The board has no valid completion with the current entries.",
            )

        # Remove placed digit from peer pencil notes
        if changed:
            for peer in PEERS[cell]:
                self._notes[peer].discard(digit)

        # Check if all 81 cells are filled without conflicts
        if not board_has_conflicts and all(all(row) for row in self._board):
            return MoveEvaluation(
                cell=cell,
                digit=digit,
                outcome=MoveOutcome.PUZZLE_COMPLETED,
                conflicting_cells=frozenset(),
                message="Congratulations! All 81 cells satisfy every Sudoku constraint!",
            )

        message = f"{cell_label(cell)} = {digit} has no row, column, or box conflict."
        if check_solvability:
            message += " The board still has a solution."
        return MoveEvaluation(
            cell=cell,
            digit=digit,
            outcome=MoveOutcome.VALID_MOVE,
            conflicting_cells=frozenset(),
            message=message,
        )

    def toggle_note(self, cell: Cell, digit: int) -> frozenset[int]:
        """Toggle a candidate pencil mark (1..9) on an empty non-given cell."""
        _validate_cell(cell)
        if type(digit) is not int or not 1 <= digit <= 9:
            raise ValueError("Pencil note digit must be an integer from 1 to 9.")
        r, c = cell
        if cell in self._givens or self._board[r][c] != 0:
            return frozenset(self._notes[cell])

        self._push_undo()
        self._redo_stack.clear()
        if digit in self._notes[cell]:
            self._notes[cell].remove(digit)
        else:
            self._notes[cell].add(digit)
        return frozenset(self._notes[cell])

    def auto_fill_domain_notes(self) -> bool:
        """Populate every blank cell's pencil notes with AC-3 reduced domains."""
        if has_conflicts(self._board):
            return False
        domains = initialize_domains(self._board)
        if not ac3(domains):
            return False
        self._push_undo()
        self._redo_stack.clear()
        for cell, cands in domains.items():
            r, c = cell
            self._notes[cell] = set(cands) if self._board[r][c] == 0 else set()
        return True

    def get_smart_hint(self, apply_move: bool = False) -> HintResult | None:
        """Compute an AC-3 / MRV logical hint for the current board."""
        # Check that the current board has a solution before offering a hint.
        target_board = self._board
        if has_conflicts(target_board):
            return None
        solution = solve_with_ac3(target_board)
        if solution is None:
            return None

        domains = initialize_domains(target_board)
        if not ac3(domains):
            return None

        # Prefer an unassigned cell that AC-3 reduced to a singleton domain
        for r in range(9):
            for c in range(9):
                if target_board[r][c] == 0 and len(domains[(r, c)]) == 1:
                    digit = next(iter(domains[(r, c)]))
                    hint = HintResult(
                        cell=(r, c),
                        digit=digit,
                        candidates=(digit,),
                        forced_by_ac3=True,
                        explanation=(
                            f"AC-3 Forced Singleton: {cell_label((r, c))} has only one remaining "
                            f"domain value {{{digit}}} after arc-consistency propagation."
                        ),
                    )
                    self.hints_used += 1
                    if apply_move:
                        self.place_digit((r, c), digit)
                    return hint

        # Otherwise choose the MRV cell and use the solution already found.
        selection = select_mrv(
            ((r, c), domains[(r, c)])
            for r in range(9)
            for c in range(9)
            if target_board[r][c] == 0
        )
        if selection is None:
            return None

        cell, cands = selection
        r, c = cell
        digit = solution[r][c]
        sorted_cands = tuple(sorted(cands))
        hint = HintResult(
            cell=cell,
            digit=digit,
            candidates=sorted_cands,
            forced_by_ac3=False,
            explanation=(
                f"MRV Variable {cell_label(cell)} has reduced domain {format_domain(sorted_cands)}; "
                f"consistent solution assigns {digit}."
            ),
        )
        self.hints_used += 1
        if apply_move:
            self.place_digit(cell, digit)
        return hint

    def undo(self) -> bool:
        """Revert the most recent board or pencil-note edit."""
        if not self._undo_stack:
            return False
        self._redo_stack.append(self._snapshot_state())
        prev = self._undo_stack.pop()
        self._restore_state(prev)
        return True

    def redo(self) -> bool:
        """Re-apply the most recently undone edit."""
        if not self._redo_stack:
            return False
        self._undo_stack.append(self._snapshot_state())
        nxt = self._redo_stack.pop()
        self._restore_state(nxt)
        return True

    def _snapshot_state(self) -> _HistoryState:
        return _HistoryState(
            board=tuple(map(tuple, self._board)),
            notes=tuple(
                tuple(tuple(sorted(self._notes[(r, c)])) for c in range(9))
                for r in range(9)
            ),
        )

    def _push_undo(self) -> None:
        self._undo_stack.append(self._snapshot_state())

    def _restore_state(self, state: _HistoryState) -> None:
        self._board = [list(row) for row in state.board]
        for r in range(9):
            for c in range(9):
                self._notes[(r, c)] = set(state.notes[r][c])
