import os
import unittest
from importlib.util import find_spec
from random import Random

if find_spec("PySide6") is not None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

from game.session import GameMode, GameSession, MoveOutcome
from model.board import empty_board
from model.constraints import has_conflicts
from puzzles.presets import (
    SAMPLE_PUZZLES,
    Difficulty,
    generate_puzzle_by_difficulty,
    get_sample_puzzle,
)
from puzzles.validation import PuzzleStatus
from solver.csp import ARCS
from solver.csp_solver import solve_with_ac3
from solver.diagnostics import SolverAlgorithm, run_solver_with_diagnostics
from solver.trace import ArcCheckEntry
from solver.trace_view import format_ac3_log


class DetailedAC3LogAndDiagnosticsTests(unittest.TestCase):
    def test_ac3_log_records_both_unchanged_and_changed_arcs_with_added_neighbors(self):
        board = get_sample_puzzle("easy_classic").to_board()
        arc_entries: list[ArcCheckEntry] = []
        solution = solve_with_ac3(board, arc_log=arc_entries.append)

        self.assertIsNotNone(solution)
        self.assertGreater(len(arc_entries), len(ARCS))
        self.assertTrue(any(not e.changed for e in arc_entries))
        self.assertTrue(any(e.changed for e in arc_entries))
        self.assertTrue(any(len(e.added_arcs) > 0 for e in arc_entries if e.changed))

        for entry in arc_entries:
            if entry.changed:
                self.assertTrue(entry.removed)
                self.assertEqual(
                    set(entry.source_before) - set(entry.removed),
                    set(entry.source_after),
                )
            else:
                self.assertEqual(entry.removed, ())
                self.assertEqual(entry.source_before, entry.source_after)
                self.assertEqual(entry.added_arcs, ())

        log_all = format_ac3_log(arc_entries)
        log_changed = format_ac3_log(arc_entries, changed_only=True)
        self.assertIn("Affected: NO", log_all)
        self.assertIn("Affected: YES", log_changed)
        self.assertNotIn("Affected: NO", log_changed)

    def test_diagnostics_timeline_supports_all_three_algorithms(self):
        board = get_sample_puzzle("intermediate_classic").to_board()
        for alg in SolverAlgorithm:
            with self.subTest(algorithm=alg):
                diag = run_solver_with_diagnostics(board, alg)
                self.assertGreater(len(diag.timeline), 0)
                self.assertEqual(diag.timeline[0].board, tuple(map(tuple, board)))
                if alg in (SolverAlgorithm.AC3_MAC, SolverAlgorithm.BACKTRACKING_ONLY):
                    self.assertTrue(diag.metrics.solved)
                    self.assertIsNotNone(diag.solution)
                    assert diag.solution is not None
                    self.assertFalse(has_conflicts(diag.solution))


class PresetTests(unittest.TestCase):
    def test_all_sample_puzzles_are_valid_and_solvable(self):
        for sample in SAMPLE_PUZZLES:
            with self.subTest(sample=sample.key):
                board = sample.to_board()
                self.assertFalse(has_conflicts(board))
                self.assertIsNotNone(solve_with_ac3(board))

    def test_difficulty_generator_produces_solvable_boards(self):
        rng = Random(99)
        for diff in Difficulty:
            with self.subTest(difficulty=diff):
                board = generate_puzzle_by_difficulty(diff, rng=rng)
                self.assertEqual(
                    sum(v != 0 for row in board for v in row),
                    diff.clue_count,
                )
                self.assertIsNotNone(solve_with_ac3(board))


class InteractiveGameSessionTests(unittest.TestCase):
    def test_interactive_mode_detects_givens_conflicts_dead_ends_and_hints(self):
        board = get_sample_puzzle("easy_classic").to_board()
        session = GameSession(board, mode=GameMode.INTERACTIVE_PLAY)

        # Cannot overwrite locked given R1C1 = 5
        ev_given = session.place_digit((0, 0), 9)
        self.assertIs(ev_given.outcome, MoveOutcome.LOCKED_GIVEN)
        self.assertEqual(session.cell_value((0, 0)), 5)

        # Direct peer conflict at R1C3 = 5 (conflicts with R1C1 = 5)
        ev_conflict = session.place_digit((0, 2), 5)
        self.assertIs(ev_conflict.outcome, MoveOutcome.CONSTRAINT_VIOLATION)
        self.assertIn((0, 0), ev_conflict.conflicting_cells)
        self.assertEqual(session.mistakes, 1)

        # Undo restores R1C3 to blank
        self.assertTrue(session.undo())
        self.assertEqual(session.cell_value((0, 2)), 0)
        self.assertTrue(session.redo())
        self.assertEqual(session.cell_value((0, 2)), 5)
        self.assertTrue(session.undo())

        # R1C3 = 1 has no direct peer conflict, but the puzzle has no completion with that move.
        ev_dead = session.place_digit((0, 2), 1)
        self.assertIs(ev_dead.outcome, MoveOutcome.UNSOLVABLE_MOVE)
        session.undo()

        # Valid move R1C3 = 4
        ev_valid = session.place_digit((0, 2), 4)
        self.assertIs(ev_valid.outcome, MoveOutcome.VALID_MOVE)

        # Notes & Smart Hint
        session.toggle_note((0, 3), 2)
        self.assertIn(2, session.cell_notes((0, 3)))
        self.assertTrue(session.auto_fill_domain_notes())
        hint = session.get_smart_hint(apply_move=True)
        self.assertIsNotNone(hint)
        assert hint is not None
        self.assertEqual(session.cell_value(hint.cell), hint.digit)

    def test_custom_mode_validates_boards(self):
        session = GameSession(empty_board(), mode=GameMode.CUSTOM_INPUT)
        session.place_digit((0, 0), 7)
        session.place_digit((0, 8), 7)
        self.assertIs(session.validate_current_board(), PuzzleStatus.CONFLICTING_GIVENS)

        session.place_digit((0, 8), 0)
        self.assertIs(session.lock_current_as_givens(), PuzzleStatus.SOLVABLE)
        self.assertIn((0, 0), session.givens)


@unittest.skipUnless(find_spec("PySide6") is not None, "PySide6 is required for GUI tests")
class PySide6StudioGUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_main_window_modes_playback_and_inspector(self):
        from gui.main_window import MainWindow

        win = MainWindow()
        self.addCleanup(win.close)
        win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        win.show()

        # Mode 1: Run AI Solver and scrub timeline
        win.run_ai_solver(auto_play=False)
        self.assertIsNotNone(win.diagnostics)
        assert win.diagnostics is not None
        self.assertTrue(win.diagnostics.metrics.solved)
        win.playback_bar.step_forward()
        win.playback_bar.jump_to_end()
        self.assertEqual(win.board_widget._board, win.diagnostics.solution)
        win.playback_bar.step_backward()
        win.playback_bar.jump_to_start()
        self.assertEqual(win.board_widget._board, [list(row) for row in win.diagnostics.initial_board])

        # Mode 2: Custom board text apply & validation
        win._mode_group.button(1).click()
        win._clear_custom_board()
        self.assertIs(win._validate_custom_board(), PuzzleStatus.SOLVABLE)

        # Mode 3: Interactive Bonus play & smart hint
        win._mode_group.button(2).click()
        win._apply_smart_hint()
        self.assertEqual(win.session.hints_used, 1)

        # Mode 4: Switch to Benchmarks tab
        win._mode_group.button(3).click()
        self.assertEqual(win._mode_stack.currentIndex(), 3)


if __name__ == "__main__":
    unittest.main()
