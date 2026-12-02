import os
import unittest
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from puzzles.presets import format_board_compact, get_sample_puzzle
from solver.diagnostics import SolverAlgorithm
from solver.trace import ContradictionFound

if find_spec("PySide6") is not None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

    from gui.main_window import MainWindow


@unittest.skipUnless(find_spec("PySide6") is not None, "PySide6 is required for GUI tests")
class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.close)
        self.board = get_sample_puzzle("easy_classic").to_board()

    def load_custom_board(self):
        self.window._mode_group.button(1).click()
        self.window._custom_text.setPlainText(format_board_compact(self.board))
        self.window._apply_custom_text_to_board()

    def test_cell_hints_toggle_hides_candidates_and_notes_without_changing_board(self):
        board = self.window.board_widget
        toggle = self.window._btn_cell_hints
        self.window.show()
        self.app.processEvents()
        grid, size = board._grid_geometry()
        given = board._cell_rect(grid, size, 0, 0).adjusted(3, 3, -3, -3).toRect()
        blank = board._cell_rect(grid, size, 0, 2).adjusted(3, 3, -3, -3).toRect()
        with_candidates = board.grab().toImage()

        toggle.click()
        without_candidates = board.grab().toImage()
        self.assertEqual(toggle.text(), "Show Cell Hints")
        self.assertNotEqual(with_candidates.copy(blank), without_candidates.copy(blank))
        self.assertEqual(with_candidates.copy(given), without_candidates.copy(given))
        toggle.click()
        self.assertEqual(board.grab().toImage().copy(blank), with_candidates.copy(blank))

        self.window._mode_group.button(2).click()
        self.window._on_board_note_toggled((0, 2), 2)
        with_note = board.grab().toImage().copy(blank)
        toggle.click()
        self.assertNotEqual(board.grab().toImage().copy(blank), with_note)
        self.assertEqual(self.window.session.cell_notes((0, 2)), frozenset({2}))
        toggle.click()
        self.assertEqual(board.grab().toImage().copy(blank), with_note)

    def test_exact_clue_count_accepts_ten_and_is_independent_of_difficulty(self):
        clues = self.window._clue_spin
        clues.lineEdit().selectAll()
        QTest.keyClicks(clues.lineEdit(), "10")
        QTest.keyClick(clues.lineEdit(), Qt.Key.Key_Return)
        self.window._diff_combo.setCurrentIndex(1)
        self.assertEqual(clues.value(), 10)

        button = next(
            button for button in self.window.findChildren(QPushButton)
            if button.text() == "Generate Exact Clues"
        )
        button.click()
        self.assertEqual(len(self.window.session.givens), 10)

    def test_tree_groups_inference_and_keeps_branches_and_steps_accessible(self):
        board = get_sample_puzzle("intermediate_classic").to_board()
        self.window.session.load_puzzle(board)
        self.window.run_ai_solver(auto_play=False)

        inspector = self.window.inspector
        root = inspector._tree.topLevelItem(0)
        children = [root.child(index) for index in range(root.childCount())]
        reductions = next(item for item in children if item.text(0).startswith("Domain reductions"))
        forced = next(item for item in children if item.text(0).startswith("Forced digits"))
        guesses = [item for item in children if item.text(0).startswith("Try ")]
        self.assertTrue(guesses)
        self.assertTrue(any("Backtracked" in item.text(0) for item in inspector._tree_branches.values()))
        inspector._expand_tree_branches()
        self.assertTrue(guesses[0].isExpanded())
        self.assertFalse(reductions.isExpanded())
        self.assertFalse(forced.isExpanded())

        step_item = reductions.child(0)
        step = step_item.data(0, Qt.ItemDataRole.UserRole)
        self.window.playback_bar.jump_to_timeline_index(step)
        self.assertFalse(reductions.isExpanded())
        self.window.playback_bar.jump_to_start()
        reductions.setExpanded(True)
        inspector._on_tree_item_clicked(step_item, 0)
        self.assertEqual(self.window.playback_bar._raw_index, step)

    def test_custom_solve_can_return_to_editing_without_locking_clues(self):
        self.load_custom_board()
        self.window._solve_custom_board()
        self.assertTrue(self.window._btn_edit_custom.isEnabled())
        self.window._btn_edit_custom.click()
        self.assertIsNone(self.window.diagnostics)
        self.assertEqual(self.window.session.board, self.board)
        self.window.board_widget.digit_entered.emit((0, 0), 0)
        self.assertEqual(self.window.session.cell_value((0, 0)), 0)

    def test_import_during_playback_restores_custom_editing(self):
        self.load_custom_board()
        self.window._solve_custom_board()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "board.sdk"
            path.write_text("0" * 81, encoding="utf-8")
            with patch("gui.main_window.QFileDialog.getOpenFileName", return_value=(str(path), "")):
                self.window._import_board_file()

        self.assertIsNone(self.window.diagnostics)
        self.window.board_widget.digit_entered.emit((0, 0), 1)
        self.assertEqual(self.window.session.cell_value((0, 0)), 1)

    def test_new_game_exits_ai_takeover(self):
        self.load_custom_board()
        self.window._play_custom_board_interactively()
        self.window._ai_finish_interactive_board()
        with patch("gui.main_window.generate_puzzle_by_difficulty", return_value=self.board):
            self.window._new_interactive_puzzle()
        self.assertIsNone(self.window.diagnostics)
        self.window.board_widget.digit_entered.emit((0, 2), 4)
        self.assertEqual(self.window.session.cell_value((0, 2)), 4)

    def test_confirmed_conflict_demo_runs_pure_ac3(self):
        self.board[0][2] = 5
        self.load_custom_board()
        combo = self.window._alg_combo
        combo.setCurrentIndex(combo.findData(SolverAlgorithm.BACKTRACKING_ONLY))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.window._solve_custom_board()
        diagnostics = self.window.diagnostics
        self.assertIs(diagnostics.algorithm, SolverAlgorithm.PURE_AC3)
        self.assertTrue(any(isinstance(event, ContradictionFound) for event in diagnostics.events))
        self.assertIs(combo.currentData(), SolverAlgorithm.BACKTRACKING_ONLY)

    def test_pencil_shortcut_and_button_share_the_same_state(self):
        self.window._mode_group.button(2).click()
        QTest.keyClick(self.window.board_widget, Qt.Key.Key_N)
        self.assertTrue(self.window._btn_pencil.isChecked())
        self.assertTrue(self.window.board_widget.pencil_mode)
        self.window._btn_pencil.click()
        self.assertFalse(self.window.board_widget.pencil_mode)

    def test_copy_and_export_include_omitted_arc_count(self):
        self.window.run_ai_solver(auto_play=False)
        diagnostics = self.window.diagnostics
        metrics = replace(diagnostics.metrics, unchanged_arcs_omitted=246)
        inspector = self.window.inspector
        inspector.set_diagnostics(replace(diagnostics, metrics=metrics))
        notice = "Omitted 246 unchanged arc checks"
        with TemporaryDirectory() as directory:
            path = Path(directory) / "arcs.txt"
            with (
                patch.object(QMessageBox, "information"),
                patch("gui.inspector_panel.QFileDialog.getSaveFileName", return_value=(str(path), "")),
            ):
                inspector._copy_ac3_log()
                inspector._export_ac3_log()
            self.assertIn(notice, self.app.clipboard().text())
            self.assertIn(notice, path.read_text(encoding="utf-8"))

    def test_window_close_interrupts_and_joins_benchmark_worker(self):
        started = Event()
        interrupted = Event()

        def wait_for_interruption(worker):
            started.set()
            for _ in range(200):
                if worker.isInterruptionRequested():
                    interrupted.set()
                    return
                worker.msleep(5)

        panel = self.window.benchmark_panel
        with patch("gui.benchmark_panel._BenchmarkWorker._run_benchmarks", wait_for_interruption):
            panel.run_benchmarks()
            worker = panel._worker
            self.assertTrue(started.wait(timeout=1))
            self.window.close()
            self.assertTrue(interrupted.is_set())
            self.assertFalse(worker.isRunning())
