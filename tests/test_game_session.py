import unittest
from unittest.mock import patch

from game import GameMode, GameSession, MoveOutcome
from model.board import empty_board
from puzzles.presets import get_sample_puzzle
from solver.csp_solver import solve_with_ac3


class GameSessionTests(unittest.TestCase):
    def test_invalid_digits_and_coordinates_leave_board_and_history_intact(self):
        board = empty_board()
        board[8][8] = 7
        session = GameSession(board, mode=GameMode.CUSTOM_INPUT)

        for digit in (True, 3.5, -1, 10):
            with self.subTest(digit=digit):
                with self.assertRaises(ValueError):
                    session.place_digit((0, 0), digit)
                with self.assertRaises(ValueError):
                    session.toggle_note((0, 0), digit)

        for cell in ((-1, -1), (9, 0), (0, 0.0), (False, 0)):
            with self.subTest(cell=cell):
                with self.assertRaises(ValueError):
                    session.place_digit(cell, 0)
                with self.assertRaises(ValueError):
                    session.toggle_note(cell, 7)

        self.assertEqual(session.board, board)
        self.assertEqual(session.cell_notes((0, 0)), frozenset())
        self.assertFalse(session.can_undo())
        self.assertFalse(session.can_redo())

    def test_feedback_claims_solvability_only_after_checking(self):
        board = empty_board()
        board[0][0] = board[0][1] = 7
        conflicting = GameSession(board, mode=GameMode.INTERACTIVE_PLAY)
        custom = GameSession(mode=GameMode.CUSTOM_INPUT)
        relaxed = GameSession(mode=GameMode.INTERACTIVE_PLAY)
        relaxed.strict_solvability_check = False

        with patch("game.session.solve_with_ac3") as solve:
            for session in (conflicting, custom, relaxed):
                with self.subTest(mode=session.mode, strict=session.strict_solvability_check):
                    move = session.place_digit((8, 8), 3)
                    self.assertIs(move.outcome, MoveOutcome.VALID_MOVE)
                    self.assertIn("no row, column, or box conflict", move.message)
                    self.assertNotIn("still has a solution", move.message)
            solve.assert_not_called()

        checked = GameSession(mode=GameMode.INTERACTIVE_PLAY)
        move = checked.place_digit((8, 8), 3)
        self.assertIs(move.outcome, MoveOutcome.VALID_MOVE)
        self.assertIn("still has a solution", move.message)

    def test_repeated_value_preserves_mistake_count_and_real_undo_history(self):
        board = empty_board()
        board[0][0] = 7
        session = GameSession(board, mode=GameMode.INTERACTIVE_PLAY)

        first = session.place_digit((0, 1), 7)
        repeat = session.place_digit((0, 1), 7)
        self.assertIs(first.outcome, MoveOutcome.CONSTRAINT_VIOLATION)
        self.assertEqual(first, repeat)
        self.assertEqual(session.mistakes, 1)

        self.assertTrue(session.undo())
        self.assertEqual(session.board, board)
        self.assertFalse(session.can_undo())
        self.assertIs(session.place_digit((0, 1), 0).outcome, MoveOutcome.CLEARED)
        self.assertTrue(session.can_redo())
        self.assertTrue(session.redo())
        self.assertEqual(session.cell_value((0, 1)), 7)

    def test_dead_end_highlights_entries_that_are_incompatible_together(self):
        solved = solve_with_ac3(get_sample_puzzle("easy_classic").to_board())
        if solved is None:
            self.fail("Expected the easy preset to have a solution")
        board = [[0 if digit in (1, 2) else digit for digit in row] for row in solved]
        first, second = (0, 7), (1, 3)

        alone = GameSession(board, mode=GameMode.INTERACTIVE_PLAY)
        self.assertIs(alone.place_digit(second, 2).outcome, MoveOutcome.VALID_MOVE)
        session = GameSession(board, mode=GameMode.INTERACTIVE_PLAY)
        self.assertIs(session.place_digit(first, 1).outcome, MoveOutcome.VALID_MOVE)
        self.assertIs(session.place_digit(second, 2).outcome, MoveOutcome.UNSOLVABLE_MOVE)
        self.assertEqual(session.all_conflicting_cells(), set())
        self.assertEqual(session.unsolvable_user_cells(), {first, second})

        self.assertTrue(session.undo())
        self.assertEqual(session.unsolvable_user_cells(), set())
        self.assertTrue(session.redo())
        self.assertEqual(session.unsolvable_user_cells(), {first, second})

    def test_dead_end_highlights_an_individually_impossible_entry(self):
        session = GameSession(
            get_sample_puzzle("easy_classic").to_board(), mode=GameMode.INTERACTIVE_PLAY
        )

        self.assertIs(session.place_digit((0, 2), 1).outcome, MoveOutcome.UNSOLVABLE_MOVE)
        self.assertEqual(session.unsolvable_user_cells(), {(0, 2)})

    def test_search_based_hint_reuses_the_solution(self):
        session = GameSession(
            get_sample_puzzle("hard_norvig").to_board(), mode=GameMode.INTERACTIVE_PLAY
        )

        with patch("game.session.solve_with_ac3", wraps=solve_with_ac3) as solve:
            hint = session.get_smart_hint()

        solve.assert_called_once()
        if hint is None:
            self.fail("Expected a search-based hint")
        self.assertFalse(hint.forced_by_ac3)
        self.assertIn(hint.digit, hint.candidates)
        self.assertEqual(session.cell_value(hint.cell), 0)


if __name__ == "__main__":
    unittest.main()
