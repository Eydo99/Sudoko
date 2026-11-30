import unittest

from model.board import empty_board, validate_board_shape_and_values
from model.constraints import BOXES, COLUMNS, PEERS, ROWS, UNITS, conflicting_peers, has_conflicts
from solver.csp import ARCS, initialize_domains


class BoardTests(unittest.TestCase):
    def test_empty_board_is_a_9_by_9_grid_of_zeros(self):
        self.assertEqual(empty_board(), [[0] * 9 for _ in range(9)])

    def test_rows_and_boards_are_independent(self):
        board = empty_board()
        another_board = empty_board()
        board[0][0] = 7

        self.assertEqual(board[1][0], 0)
        self.assertEqual(another_board[0][0], 0)

    def test_shape_validation_accepts_all_allowed_values(self):
        board = empty_board()
        board[0] = list(range(1, 10))
        board[1][0] = 1

        self.assertTrue(validate_board_shape_and_values(board))

    def test_shape_validation_rejects_malformed_grids(self):
        malformed_grids = {
            "too few rows": empty_board()[:-1],
            "too many rows": empty_board() + [[0] * 9],
            "short row": [[0] * 8] + empty_board()[1:],
            "long row": [[0] * 10] + empty_board()[1:],
            "tuple row": [(0,) * 9] + empty_board()[1:],
            "tuple grid": tuple(empty_board()),
        }
        for name, board in malformed_grids.items():
            with self.subTest(grid=name):
                self.assertFalse(validate_board_shape_and_values(board))

    def test_shape_validation_rejects_invalid_cell_values(self):
        for value in (-1, 10, "7", 7.0, True, None):
            with self.subTest(value=value):
                board = empty_board()
                board[0][0] = value

                self.assertFalse(validate_board_shape_and_values(board))


class ConstraintTests(unittest.TestCase):
    def test_units_contain_the_correct_cells(self):
        cells = {(row, col) for row in range(9) for col in range(9)}
        self.assertEqual((len(ROWS), len(COLUMNS), len(BOXES)), (9, 9, 9))
        self.assertEqual(len(UNITS), 27)
        self.assertEqual(len(set(UNITS)), 27)
        self.assertTrue(all(len(unit) == 9 for unit in UNITS))

        for index in range(9):
            with self.subTest(index=index):
                self.assertEqual(set(ROWS[index]), {cell for cell in cells if cell[0] == index})
                self.assertEqual(set(COLUMNS[index]), {cell for cell in cells if cell[1] == index})
                self.assertEqual(
                    set(BOXES[index]),
                    {(row, col) for row, col in cells if (row // 3) * 3 + col // 3 == index},
                )

    def test_every_cell_has_exactly_its_20_sudoku_peers(self):
        cells = {(row, col) for row in range(9) for col in range(9)}
        self.assertEqual(set(PEERS), cells)

        for row, col in sorted(cells):
            cell = (row, col)
            with self.subTest(cell=cell):
                expected = {
                    (other_row, other_col)
                    for other_row, other_col in cells - {cell}
                    if other_row == row
                    or other_col == col
                    or (other_row // 3, other_col // 3) == (row // 3, col // 3)
                }
                self.assertEqual(PEERS[cell], expected)
                self.assertEqual(len(PEERS[cell]), 20)

    def test_moves_and_boards_detect_row_column_and_box_conflicts(self):
        for peer in ((0, 8), (8, 0), (1, 1)):
            with self.subTest(peer=peer):
                board = empty_board()
                row, col = peer
                board[row][col] = 7

                self.assertEqual(conflicting_peers(board, (0, 0), 7), {peer})
                self.assertEqual(conflicting_peers(board, (0, 0), 4), set())
                self.assertFalse(has_conflicts(board))

                board[0][0] = 7
                self.assertTrue(has_conflicts(board))

    def test_conflict_check_ignores_blanks_the_cell_itself_and_non_peers(self):
        board = empty_board()
        self.assertFalse(has_conflicts(board))
        board[0][0] = board[8][8] = 7

        self.assertEqual(conflicting_peers(board, (0, 0), 0), set())
        self.assertEqual(conflicting_peers(board, (0, 0), 7), set())
        self.assertFalse(has_conflicts(board))

    def test_proposed_move_reports_all_conflicting_peers(self):
        board = empty_board()
        expected = {(0, 8), (8, 0), (1, 1)}
        for row, col in expected:
            board[row][col] = 7

        self.assertEqual(conflicting_peers(board, (0, 0), 7), expected)
        self.assertEqual(board[0][0], 0)


class CSPTests(unittest.TestCase):
    def test_givens_and_blanks_get_their_expected_domains(self):
        board = empty_board()
        givens = {(0, 0): 1, (4, 4): 7, (8, 8): 9}
        for (row, col), digit in givens.items():
            board[row][col] = digit

        domains = initialize_domains(board)

        self.assertEqual(len(domains), 81)
        self.assertEqual(domains.keys(), PEERS.keys())
        for cell, candidates in domains.items():
            with self.subTest(cell=cell):
                expected = {givens[cell]} if cell in givens else set(range(1, 10))
                self.assertEqual(candidates, expected)

    def test_domains_are_independent_and_leave_the_board_unchanged(self):
        board = empty_board()
        board[0][0] = 7
        original = [row.copy() for row in board]
        domains = initialize_domains(board)
        another_set_of_domains = initialize_domains(board)

        domains[(0, 1)].remove(7)

        self.assertIn(7, domains[(0, 2)])
        self.assertIn(7, another_set_of_domains[(0, 1)])
        self.assertEqual(board, original)

    def test_arcs_include_each_directed_peer_pair_once(self):
        arcs = set(ARCS)
        expected = {(cell, peer) for cell, peers in PEERS.items() for peer in peers}

        self.assertEqual(len(ARCS), 1620)
        self.assertEqual(arcs, expected)
        self.assertTrue(all(source != target for source, target in arcs))
        self.assertTrue(all((target, source) in arcs for source, target in arcs))


if __name__ == "__main__":
    unittest.main()
