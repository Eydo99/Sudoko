import unittest
from unittest.mock import patch

from model.board import empty_board
from solver.csp import ARCS
from solver.csp_solver import solve_with_ac3
from solver.diagnostics import SolverAlgorithm, _TimelineRecorder, run_solver_with_diagnostics
from solver.trace import (
    ROOT_BRANCH,
    Backtracked,
    CandidatesRemoved,
    ContradictionFound,
    DigitForced,
    GuessMade,
    SolveFinished,
    SolveStarted,
    TraceEvent,
)
from solver.trace_view import format_ac3_log, format_trace_tree, iter_trace_frames


class TraceViewTests(unittest.TestCase):
    def test_tree_indents_guesses_under_their_parent_branches(self):
        events = [
            SolveStarted(tuple(map(tuple, empty_board()))),
            GuessMade(1, ROOT_BRANCH, (0, 0), 7),
            CandidatesRemoved(1, ((0, 1), (0, 0)), (7,), (3,)),
            DigitForced(1, (0, 1), 3),
            GuessMade(2, 1, (1, 0), 9),
            ContradictionFound(2, (1, 1)),
            Backtracked(2),
            Backtracked(1),
            GuessMade(3, ROOT_BRANCH, (0, 0), 4),
        ]

        self.assertEqual(
            format_trace_tree(iter(events)).splitlines(),
            [
                "Initial puzzle (branch 0)",
                "  Guess R1C1 = 7 (branch 1)",
                "    Remove 7 from R1C2 after checking R1C1 (remaining: 3)",
                "    Force R1C2 = 3",
                "    Guess R2C1 = 9 (branch 2)",
                "      Contradiction: R2C2 has no candidates",
                "      Backtrack from branch 2",
                "    Backtrack from branch 1",
                "  Guess R1C1 = 4 (branch 3)",
            ],
        )

    def test_replay_matches_real_solves_and_restores_failed_branches(self):
        puzzles = (
            (
                "530070000 600195000 098000060 800060003 400803001 "
                "700020006 060000280 000419005 000080079",
                False,
            ),
            (
                "100007090 030020008 009600500 005300900 010080002 "
                "600004000 300000010 040000007 007000300",
                True,
            ),
        )
        for rows, expects_backtracking in puzzles:
            with self.subTest(backtracking=expects_backtracking):
                board = [[int(digit) for digit in row] for row in rows.split()]
                original = tuple(map(tuple, board))
                events: list[TraceEvent] = []
                solution = solve_with_ac3(board, emit=events.append)
                if solution is None:
                    self.fail("Expected a solved puzzle")

                frames = list(iter_trace_frames(events))
                self.assertEqual([frame.event for frame in frames], events)
                self.assertEqual(frames[0].board, original)
                self.assertEqual(frames[-1].board, tuple(map(tuple, solution)))
                self.assertEqual(frames[-2].board, frames[-1].board)
                self.assertTrue(format_trace_tree(events).endswith("Solved"))

                parent_boards = {}
                backtracked = False
                for previous, current in zip(frames, frames[1:]):
                    event = current.event
                    if isinstance(event, (GuessMade, DigitForced)):
                        row, col = event.cell
                        self.assertEqual(previous.board[row][col], 0)
                        self.assertEqual(current.board[row][col], event.digit)
                        if isinstance(event, GuessMade):
                            parent_boards[event.branch_id] = previous.board
                    elif isinstance(event, Backtracked):
                        self.assertEqual(current.board, parent_boards.pop(event.branch_id))
                        backtracked = True
                self.assertEqual(backtracked, expects_backtracking)

    def test_failed_solve_shows_removal_contradiction_and_outcome(self):
        board = empty_board()
        board[0][0] = board[0][1] = 7
        events: list[TraceEvent] = []

        self.assertIsNone(solve_with_ac3(board, emit=events.append))
        self.assertEqual(
            events[1:],
            [
                CandidatesRemoved(ROOT_BRANCH, ((0, 0), (0, 1)), (7,), ()),
                ContradictionFound(ROOT_BRANCH, (0, 0)),
                SolveFinished(ROOT_BRANCH, None),
            ],
        )
        self.assertTrue(format_trace_tree(events).endswith("No solution"))
        self.assertEqual(list(iter_trace_frames(events))[-1].board, tuple(map(tuple, board)))

    def test_empty_trace_has_no_tree_or_frames(self):
        self.assertEqual(format_trace_tree([]), "")
        self.assertEqual(list(iter_trace_frames([])), [])


class DiagnosticsTests(unittest.TestCase):
    def test_backtracking_diagnostics_reject_conflicting_givens_on_a_full_board(self):
        board = [[(row * 3 + row // 3 + col) % 9 + 1 for col in range(9)] for row in range(9)]
        board[0][0] = board[0][1]

        with self.assertRaisesRegex(ValueError, "conflicting givens"):
            run_solver_with_diagnostics(board, SolverAlgorithm.BACKTRACKING_ONLY)

    def test_compact_diagnostics_distinguish_uncollected_arc_counts_from_zero(self):
        board = empty_board()
        pure_result = run_solver_with_diagnostics(
            board, SolverAlgorithm.PURE_AC3, record_all_arcs=False
        )
        backtracking_result = run_solver_with_diagnostics(
            board, SolverAlgorithm.BACKTRACKING_ONLY, record_all_arcs=False
        )

        self.assertIsNone(pure_result.metrics.arcs_checked)
        self.assertEqual(backtracking_result.metrics.arcs_checked, 0)
        self.assertEqual(pure_result.arc_log, ())

    def test_detailed_diagnostics_disclose_checks_omitted_by_the_cap(self):
        recorder = _TimelineRecorder(max_unchanged_arcs=2)
        with patch("solver.diagnostics._TimelineRecorder", return_value=recorder):
            result = run_solver_with_diagnostics(empty_board(), SolverAlgorithm.PURE_AC3)

        self.assertEqual(result.metrics.arcs_checked, len(ARCS))
        self.assertEqual(len(result.arc_log), 2)
        omitted = result.metrics.unchanged_arcs_omitted
        self.assertEqual(omitted, len(ARCS) - 2)
        log = format_ac3_log(result.arc_log, unchanged_arcs_omitted=omitted)
        self.assertTrue(log.startswith(f"Omitted {omitted} unchanged arc checks"))

    def test_arc_log_and_timeline_explain_why_a_contradiction_adds_no_arcs(self):
        board = empty_board()
        board[0][0] = board[0][1] = 7
        result = run_solver_with_diagnostics(board, SolverAlgorithm.PURE_AC3)

        explanation = "propagation stopped because the source domain is empty"
        self.assertIn(explanation, format_ac3_log(result.arc_log))
        revision = next(step for step in result.timeline if step.kind == "arc_revised")
        self.assertIn(explanation, revision.detail)


if __name__ == "__main__":
    unittest.main()
