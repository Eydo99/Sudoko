import json
import unittest

from model.board import empty_board
from puzzles.presets import format_board_compact, format_board_text, get_sample_puzzle, parse_board_text


class BoardTextTests(unittest.TestCase):
    def test_supported_text_formats_round_trip(self):
        board = get_sample_puzzle("easy_classic").to_board()
        formats = {
            "JSON": json.dumps(board),
            "compact": format_board_compact(board).replace("0", "_"),
            "comma-separated rows": "\n".join(",".join(map(str, row)) for row in board),
            "plain rows": format_board_text(board),
            "boxed rows": format_board_text(board, pretty=True),
            "compact boxes": "\n".join(
                " | ".join(row[index : index + 3] for index in (0, 3, 6))
                for row in format_board_text(board).splitlines()
            ),
        }
        for name, text in formats.items():
            with self.subTest(format=name):
                self.assertEqual(parse_board_text(text), board)

    def test_short_and_long_rows_do_not_cancel_each_other_out(self):
        grid = "\n".join(["0" * 8, "0" * 10] + ["0" * 9] * 7)

        with self.assertRaisesRegex(ValueError, "Row 1 must have exactly 9 cells"):
            parse_board_text(grid)

    def test_signed_and_multidigit_entries_are_rejected(self):
        for token in ("-1", "+1", "10"):
            with self.subTest(token=token):
                first_row = f"{token} 0 0 0 0 0 0 0 0"
                second_row = "0" * (8 if token == "10" else 9)
                grid = "\n".join([first_row, second_row] + ["0" * 9] * 7)
                with self.assertRaises(ValueError):
                    parse_board_text(grid)

    def test_multidigit_comma_entries_are_not_treated_as_compact_boxes(self):
        grid = "\n".join(["123,456,789"] + ["0" * 9] * 8)

        with self.assertRaises(ValueError):
            parse_board_text(grid)

    def test_invalid_json_cells_are_rejected(self):
        for value in (-1, 10, True, "7"):
            with self.subTest(value=value):
                board = empty_board()
                board[0][0] = value
                with self.assertRaisesRegex(ValueError, "JSON board must be a 9x9 grid"):
                    parse_board_text(json.dumps(board))


if __name__ == "__main__":
    unittest.main()
