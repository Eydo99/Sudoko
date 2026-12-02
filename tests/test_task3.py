import unittest
from collections.abc import Iterable
from unittest.mock import patch

from model.board import Board, empty_board, validate_board_shape_and_values
from model.constraints import PEERS, has_conflicts
from solver import csp_solver
from solver.ac3 import ac3, revise
from solver.csp import ARCS, Arc, Domains, domains_to_board, initialize_domains
from solver.csp_solver import solve_pure_ac3, solve_with_ac3
from solver.diagnostics import SolverAlgorithm, run_solver_with_diagnostics
from solver.trace import SolveStatus
from solver.trace_view import format_trace_tree


def board_from_rows(rows: str) -> Board:
    return [[int(digit) for digit in row] for row in rows.split()]


class ArcRevisionTests(unittest.TestCase):
    def test_revise_removes_only_the_unsupported_source_candidate(self):
        source, target = (0, 0), (0, 1)
        domains = {source: {3, 7}, target: {7}}

        self.assertTrue(revise(domains, source, target))
        self.assertEqual(domains, {source: {3}, target: {7}})

    def test_revise_keeps_a_candidate_with_at_least_one_support(self):
        source, target = (0, 0), (0, 1)
        domains = {source: {3, 7}, target: {4, 7}}

        self.assertFalse(revise(domains, source, target))
        self.assertEqual(domains, {source: {3, 7}, target: {4, 7}})

    def test_revise_empties_a_domain_when_every_candidate_is_unsupported(self):
        source, target = (0, 0), (0, 1)
        for candidates in ({7}, set()):
            with self.subTest(target_candidates=candidates):
                domains = {source: {7}, target: candidates.copy()}

                self.assertTrue(revise(domains, source, target))
                self.assertEqual(domains, {source: set(), target: candidates})


class AC3Tests(unittest.TestCase):
    def test_ac3_requeues_an_earlier_arc_after_a_later_reduction(self):
        first, second, third = (0, 0), (0, 1), (0, 2)
        domains = initialize_domains(empty_board())
        domains[first], domains[second], domains[third] = {2, 3}, {1, 2}, {1}

        with patch("solver.ac3.revise", wraps=revise) as checked:
            self.assertTrue(ac3(domains))

        self.assertEqual((domains[first], domains[second], domains[third]), ({3}, {2}, {1}))
        checks_of_first_arc = sum(call.args[1:] == (first, second) for call in checked.call_args_list)
        self.assertGreaterEqual(checks_of_first_arc, 2)

    def test_ac3_reaches_a_fixed_point(self):
        board = empty_board()
        board[0][0] = 7
        domains = initialize_domains(board)

        self.assertTrue(ac3(domains))
        for source, target in ARCS:
            for candidate in domains[source]:
                self.assertTrue(any(candidate != peer_digit for peer_digit in domains[target]))

        fixed_point = {cell: candidates.copy() for cell, candidates in domains.items()}
        self.assertTrue(ac3(domains))
        self.assertEqual(domains, fixed_point)

    def test_ac3_detects_a_contradiction_between_two_givens(self):
        board = empty_board()
        board[0][0] = board[0][1] = 7
        domains = initialize_domains(board)

        self.assertFalse(ac3(domains))
        self.assertEqual(domains[(0, 0)], set())

    def test_ac3_rejects_an_already_empty_domain(self):
        domains = initialize_domains(empty_board())
        domains[(0, 0)].clear()

        self.assertFalse(ac3(domains))

    def test_starting_with_affected_arcs_matches_a_full_queue(self):
        cell = (0, 0)
        domains = initialize_domains(empty_board())
        self.assertTrue(ac3(domains))
        domains[cell] = {7}
        full_queue_domains = {position: values.copy() for position, values in domains.items()}

        self.assertTrue(ac3(domains, arcs=((peer, cell) for peer in PEERS[cell])))
        self.assertTrue(ac3(full_queue_domains))
        self.assertEqual(domains, full_queue_domains)
        self.assertNotIn(7, domains[(0, 1)])


class DomainConversionTests(unittest.TestCase):
    def test_conversion_fills_singletons_and_leaves_other_cells_blank(self):
        board = empty_board()
        board[0][1:] = list(range(1, 9))
        domains = initialize_domains(board)
        self.assertTrue(ac3(domains))
        original_domains = {cell: candidates.copy() for cell, candidates in domains.items()}

        converted = domains_to_board(domains)

        self.assertEqual(converted[0], [9, 1, 2, 3, 4, 5, 6, 7, 8])
        self.assertEqual(converted[8][8], 0)
        self.assertEqual(board[0][0], 0)
        self.assertEqual(domains, original_domains)

    def test_conversion_rejects_an_empty_domain(self):
        domains = initialize_domains(empty_board())
        domains[(0, 0)].clear()

        with self.assertRaises(ValueError):
            domains_to_board(domains)


class CSPSolverTests(unittest.TestCase):
    def assert_solution(self, board: Board, solution: Board | None) -> None:
        if solution is None:
            self.fail("Expected a solved board")
        self.assertTrue(validate_board_shape_and_values(solution))
        self.assertTrue(all(all(row) for row in solution))
        self.assertFalse(has_conflicts(solution))
        for row, values in enumerate(board):
            for col, given in enumerate(values):
                if given:
                    self.assertEqual(solution[row][col], given)

    def test_easy_board_is_solved_in_one_ac3_pass(self):
        board = board_from_rows(
            "530070000 600195000 098000060 800060003 400803001 "
            "700020006 060000280 000419005 000080079"
        )
        original = [row.copy() for row in board]

        with patch.object(csp_solver, "ac3", wraps=ac3) as propagate:
            solution = solve_with_ac3(board)

        propagate.assert_called_once()
        self.assertEqual(board, original)
        self.assert_solution(original, solution)

    def test_failed_guesses_leave_existing_domain_states_intact(self):
        board = board_from_rows(
            "100007090 030020008 009600500 005300900 010080002 "
            "600004000 300000010 040000007 007000300"
        )
        original = [row.copy() for row in board]
        prior_states: list[tuple[Domains, Domains]] = []
        failed_guesses = 0

        def track_propagation(domains: Domains, *, arcs: Iterable[Arc] | None = None, **trace_options) -> bool:
            nonlocal failed_guesses
            if arcs is None:
                consistent = ac3(domains, **trace_options)
            else:
                consistent = ac3(domains, arcs=arcs, **trace_options)
                if not consistent:
                    failed_guesses += 1
            snapshot = {cell: candidates.copy() for cell, candidates in domains.items()}
            prior_states.append((domains, snapshot))
            return consistent

        with patch.object(csp_solver, "ac3", side_effect=track_propagation):
            solution = solve_with_ac3(board)

        self.assertGreater(failed_guesses, 0)
        for domains, snapshot in prior_states:
            self.assertEqual(domains, snapshot)
        self.assertEqual(board, original)
        self.assert_solution(original, solution)

    def test_solver_rejects_unsolvable_and_malformed_boards(self):
        board = board_from_rows(
            "012345678 000000000 000000000 023456781 090000000 "
            "000000000 000000000 000000000 000000000"
        )
        original = [row.copy() for row in board]
        self.assertFalse(has_conflicts(board))

        self.assertIsNone(solve_with_ac3(board))
        self.assertIsNone(solve_with_ac3(board[:-1]))
        self.assertEqual(board, original)


class PureAC3Tests(unittest.TestCase):
    def test_stalled_puzzle_preserves_domains_from_one_pass(self):
        board = empty_board()
        board[0][1:] = list(range(1, 9))
        original = [row.copy() for row in board]
        expected = initialize_domains(board)
        self.assertTrue(ac3(expected))

        with patch.object(csp_solver, "ac3", wraps=ac3) as propagate:
            result = solve_pure_ac3(board)

        propagate.assert_called_once()
        self.assertIs(result.status, SolveStatus.STALLED)
        self.assertEqual(result.domains, expected)
        self.assertEqual(result.board, domains_to_board(expected))
        self.assertEqual(board, original)
        self.assertEqual(expected[(0, 0)], {9})

    def test_solved_result_has_a_complete_board(self):
        board = board_from_rows(
            "530070000 600195000 098000060 800060003 400803001 "
            "700020006 060000280 000419005 000080079"
        )

        result = solve_pure_ac3(board)

        self.assertIs(result.status, SolveStatus.SOLVED)
        if result.board is None:
            self.fail("Expected a solved board")
        self.assertTrue(all(all(row) for row in result.board))
        self.assertFalse(has_conflicts(result.board))

    def test_contradiction_and_invalid_input_have_distinct_statuses(self):
        board = empty_board()
        board[0][0] = board[0][1] = 7
        events = []

        result = solve_pure_ac3(board, emit=events.append)

        self.assertIs(result.status, SolveStatus.CONTRADICTION)
        self.assertEqual(result.board, board)
        if result.domains is None:
            self.fail("Expected the domains that produced the contradiction")
        self.assertEqual(result.domains[(0, 0)], set())
        self.assertTrue(format_trace_tree(events).endswith("AC-3 found a contradiction"))
        self.assertIs(solve_pure_ac3(board[:-1]).status, SolveStatus.INVALID_INPUT)

    def test_stalled_status_and_domains_reach_both_diagnostics_timelines(self):
        board = empty_board()
        board[0][1:] = list(range(1, 9))
        domains = initialize_domains(board)
        self.assertTrue(ac3(domains))
        expected_domains = tuple(
            tuple(tuple(sorted(domains[(row, col)])) for col in range(9))
            for row in range(9)
        )

        for record_all_arcs in (True, False):
            with self.subTest(record_all_arcs=record_all_arcs):
                result = run_solver_with_diagnostics(
                    board, SolverAlgorithm.PURE_AC3, record_all_arcs=record_all_arcs
                )
                last_step = result.timeline[-1]
                self.assertIsNone(result.solution)
                self.assertEqual(last_step.title, "AC-3 stalled")
                self.assertEqual(last_step.board, tuple(map(tuple, result.partial_board)))
                self.assertEqual(last_step.domains, expected_domains)
                self.assertTrue(format_trace_tree(result.events).endswith("AC-3 stalled"))


if __name__ == "__main__":
    unittest.main()
