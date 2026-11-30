import unittest
from random import Random
from unittest.mock import patch

from model.board import Board, empty_board, validate_board_shape_and_values
from model.constraints import has_conflicts
from puzzles import generator, validation
from puzzles.generator import generate_completed_board, generate_puzzle
from puzzles.validation import PuzzleStatus, validate_puzzle
from solver import backtracking
from solver.backtracking import (
    backtracking_search,
    legal_candidates,
    order_domain_values,
    select_unassigned_var,
)


def blocked_board() -> Board:
    board = empty_board()
    board[0][1:] = list(range(1, 9))
    board[3][1:] = [2, 3, 4, 5, 6, 7, 8, 1]
    board[4][1] = 9
    return board


class SearchHeuristicTests(unittest.TestCase):
    def test_legal_candidates_exclude_digits_in_all_three_units(self):
        board = empty_board()
        self.assertEqual(legal_candidates(board, (0, 0)), set(range(1, 10)))
        board[0][8] = 2
        board[8][0] = 5
        board[1][1] = 7
        board[8][8] = 4

        self.assertEqual(legal_candidates(board, (0, 0)), {1, 3, 4, 6, 8, 9})

    def test_mrv_selects_the_blank_with_the_fewest_candidates(self):
        board = empty_board()
        board[8][:8] = list(range(1, 9))

        self.assertEqual(select_unassigned_var(board), ((8, 8), {9}))

    def test_mrv_breaks_ties_in_row_order(self):
        self.assertEqual(select_unassigned_var(empty_board()), ((0, 0), set(range(1, 10))))

    def test_mrv_finds_a_blocked_cell_after_a_forced_cell(self):
        board = blocked_board()

        self.assertEqual(legal_candidates(board, (0, 0)), {9})
        self.assertEqual(select_unassigned_var(board), ((3, 0), set()))

    def test_lcv_prioritizes_less_constraining_digits_then_smaller_digits(self):
        board = empty_board()
        board[8][1] = 7

        self.assertEqual(order_domain_values(board, (0, 0), {3, 4, 7}), [7, 3, 4])
        self.assertEqual(order_domain_values(board, (0, 0), {7}), [7])
        self.assertEqual(order_domain_values(board, (0, 0), set()), [])

    def test_random_lcv_varies_ties_while_preserving_the_best_score(self):
        board = empty_board()
        board[8][1] = 7

        orders = {
            tuple(order_domain_values(board, (0, 0), {3, 4, 7}, rng=Random(seed)))
            for seed in range(10)
        }

        self.assertEqual(orders, {(7, 3, 4), (7, 4, 3)})


class BacktrackingTests(unittest.TestCase):
    def test_search_solves_a_puzzle_and_restores_failed_branches(self):
        rows = (
            "100007090", "030020008", "009600500",
            "005300900", "010080002", "600004000",
            "300000010", "040000007", "007000300",
        )
        board = [[int(digit) for digit in row] for row in rows]
        original = [row.copy() for row in board]
        search_step = backtracking._backtrack
        failures = 0

        def check_failed_branch(working_board, rng=None):
            nonlocal failures
            before = [row.copy() for row in working_board]
            success = search_step(working_board, rng)
            if not success:
                failures += 1
                self.assertEqual(working_board, before)
            return success

        with patch.object(backtracking, "_backtrack", side_effect=check_failed_branch):
            solution = backtracking_search(board)

        self.assertGreater(failures, 0)
        self.assertEqual(board, original)
        assert solution is not None
        self.assertTrue(validate_board_shape_and_values(solution))
        self.assertTrue(all(all(row) for row in solution))
        self.assertFalse(has_conflicts(solution))
        self.assertIsNone(select_unassigned_var(solution))
        for row, values in enumerate(original):
            for col, given in enumerate(values):
                if given:
                    self.assertEqual(solution[row][col], given)

    def test_search_returns_none_without_changing_unsolvable_input(self):
        board = blocked_board()
        original = [row.copy() for row in board]

        self.assertIsNone(backtracking_search(board))
        self.assertEqual(board, original)


class PuzzleValidationTests(unittest.TestCase):
    def test_validation_reports_malformed_input_and_duplicate_givens_first(self):
        duplicates = empty_board()
        duplicates[0][0] = duplicates[0][8] = 7
        malformed = duplicates[:-1]

        with patch.object(validation, "backtracking_search") as search:
            self.assertIs(validate_puzzle(malformed), PuzzleStatus.INVALID_STRUCTURE)
            self.assertIs(validate_puzzle(duplicates), PuzzleStatus.CONFLICTING_GIVENS)
        search.assert_not_called()

    def test_validation_reports_a_conflict_free_but_unsolvable_puzzle(self):
        board = blocked_board()
        self.assertFalse(has_conflicts(board))

        self.assertIs(validate_puzzle(board), PuzzleStatus.UNSOLVABLE)

    def test_validation_accepts_a_solvable_puzzle_without_mutating_it(self):
        board = empty_board()
        board[0][0] = 7
        original = [row.copy() for row in board]

        self.assertIs(validate_puzzle(board), PuzzleStatus.SOLVABLE)
        self.assertEqual(board, original)


class GenerationTests(unittest.TestCase):
    def test_completed_boards_are_valid_and_seeded(self):
        first = generate_completed_board(Random(17))
        second = generate_completed_board(Random(42))

        self.assertEqual(first, generate_completed_board(Random(17)))
        self.assertNotEqual(first, second)
        for board in (first, second):
            self.assertTrue(validate_board_shape_and_values(board))
            self.assertTrue(all(all(row) for row in board))
            self.assertFalse(has_conflicts(board))

    def test_puzzles_preserve_the_requested_number_of_clues_and_can_be_solved(self):
        solution = generate_completed_board(Random(17))
        for clue_count in (0, 1, 30, 80, 81):
            with self.subTest(clue_count=clue_count):
                puzzle = generate_puzzle(clue_count, Random(17))
                self.assertTrue(validate_board_shape_and_values(puzzle))
                self.assertEqual(sum(digit != 0 for row in puzzle for digit in row), clue_count)
                for row, values in enumerate(puzzle):
                    for col, digit in enumerate(values):
                        self.assertIn(digit, (0, solution[row][col]))
                self.assertIs(validate_puzzle(puzzle), PuzzleStatus.SOLVABLE)

    def test_puzzle_seed_controls_clue_positions(self):
        solution = generate_completed_board(Random(17))
        with patch.object(generator, "generate_completed_board", return_value=solution):
            first = generate_puzzle(30, Random(17))
            self.assertEqual(first, generate_puzzle(30, Random(17)))
            self.assertNotEqual(first, generate_puzzle(30, Random(42)))

        self.assertTrue(all(all(row) for row in solution))

    def test_puzzle_generation_rejects_invalid_clue_counts(self):
        for count in (-1, 82):
            with self.subTest(count=count), self.assertRaises(ValueError):
                generate_puzzle(count)
        for count in (30.0, True):
            with self.subTest(count=count), self.assertRaises(TypeError):
                generate_puzzle(count)


if __name__ == "__main__":
    unittest.main()
