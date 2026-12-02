import json
import re
from dataclasses import dataclass
from enum import Enum
from random import Random

from model.board import Board, validate_board_shape_and_values
from solver.csp_solver import solve_pure_ac3
from solver.trace import SolveStatus

from .generator import generate_puzzle


class Difficulty(Enum):
    """Standard Sudoku difficulty tiers used in Mode 1 and Deliverable Benchmarks."""

    EASY = "Easy"
    INTERMEDIATE = "Intermediate"
    HARD = "Hard"

    @property
    def clue_count(self) -> int:
        match self:
            case Difficulty.EASY:
                return 38
            case Difficulty.INTERMEDIATE:
                return 30
            case Difficulty.HARD:
                return 24


@dataclass(frozen=True)
class SamplePuzzle:
    """Named Sudoku board preset with description and difficulty tag."""

    key: str
    name: str
    difficulty: Difficulty
    description: str
    rows: tuple[str, ...]

    def to_board(self) -> Board:
        return [[int(ch) for ch in row] for row in self.rows]


# Curated sample boards including the exact puzzle from Page 1 of Assignment_2_Part_B.pdf
SAMPLE_PUZZLES: tuple[SamplePuzzle, ...] = (
    SamplePuzzle(
        key="pdf_cover",
        name="Assignment PDF Cover Puzzle",
        difficulty=Difficulty.INTERMEDIATE,
        description=(
            "38-clue Sudoku from page 1 of Assignment 2 - Part B. "
            "The initial AC-3 pass forces 31 digits before search begins."
        ),
        rows=(
            "790013600",
            "400070300",
            "100240975",
            "500600207",
            "070001800",
            "806920500",
            "601002053",
            "300000409",
            "024035000",
        ),
    ),
    SamplePuzzle(
        key="easy_classic",
        name="Classic Easy (Pure AC-3 Solvable)",
        difficulty=Difficulty.EASY,
        description="30-clue puzzle solved completely in a single AC-3 propagation pass (0 guesses, 0 backtracks).",
        rows=(
            "530070000",
            "600195000",
            "098000060",
            "800060003",
            "400803001",
            "700020006",
            "060000280",
            "000419005",
            "000080079",
        ),
    ),
    SamplePuzzle(
        key="intermediate_classic",
        name="Intermediate Challenge",
        difficulty=Difficulty.INTERMEDIATE,
        description="28-clue board where AC-3 prunes domains before a short backtracking search.",
        rows=(
            "000000907",
            "000420180",
            "000705026",
            "100904000",
            "050000040",
            "000507009",
            "920108000",
            "034059000",
            "507000000",
        ),
    ),
    SamplePuzzle(
        key="hard_norvig",
        name="Hard Branching Puzzle (AC-3 + MAC)",
        difficulty=Difficulty.HARD,
        description="23-clue board where pure AC-3 stalls and backtracking with AC-3 solves the puzzle.",
        rows=(
            "100007090",
            "030020008",
            "009600500",
            "005300900",
            "010080002",
            "600004000",
            "300000010",
            "040000007",
            "007000300",
        ),
    ),
    SamplePuzzle(
        key="hard_escargot",
        name="Expert Stress Test (Inkala Hard)",
        difficulty=Difficulty.HARD,
        description="21-clue world-famous hard Sudoku testing MRV + LCV + MAC backtracking resilience.",
        rows=(
            "800000000",
            "003600000",
            "070090200",
            "050007000",
            "000045700",
            "000100030",
            "001000068",
            "008500010",
            "090000400",
        ),
    ),
)


def get_sample_puzzle(key: str) -> SamplePuzzle:
    """Lookup a built-in sample puzzle by key."""
    for sample in SAMPLE_PUZZLES:
        if sample.key == key:
            return sample
    raise KeyError(f"Unknown sample puzzle key: {key!r}")


def generate_puzzle_by_difficulty(
    difficulty: Difficulty,
    rng: Random | None = None,
) -> Board:
    """Generate a solvable puzzle using clue counts as approximate difficulty levels.

    Easy uses 38 clues and prefers boards solved by AC-3 alone. Intermediate
    uses the first 30-clue board generated. Hard uses 24 clues and prefers boards
    where AC-3 stalls. Easy and Hard return the last candidate if none meets the
    preference after 12 attempts.
    """
    if rng is None:
        rng = Random()

    clues = difficulty.clue_count
    best_candidate: Board | None = None

    for _ in range(12):
        candidate = generate_puzzle(clues, rng=rng)
        best_candidate = candidate
        status = solve_pure_ac3(candidate).status

        if difficulty is Difficulty.EASY and status is SolveStatus.SOLVED:
            return candidate
        if difficulty is Difficulty.HARD and status is SolveStatus.STALLED:
            return candidate
        if difficulty is Difficulty.INTERMEDIATE:
            return candidate

    assert best_candidate is not None
    return best_candidate


def parse_board_text(text: str) -> Board:
    """Parse a user-supplied Sudoku board representation from flexible text formats.

    Accepted formats:
    - JSON 9x9 array of integers: [[5, 3, 0, ...], ...]
    - One line of 81 cells using digits 1..9 and 0 / . / _ / * for empty cells
    - Nine rows of nine cells with optional spaces, commas, and ASCII box borders
    """
    stripped = text.strip()
    if not stripped:
        raise ValueError("Board input is empty. Paste 81 digits/dots or 9 rows.")

    # Try JSON array first when bracketed
    if stripped.startswith("[") and stripped.endswith("]"):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            pass
        else:
            if not validate_board_shape_and_values(parsed):
                raise ValueError("JSON board must be a 9x9 grid of integers from 0 to 9.")
            return parsed

    # Skip blank lines and ASCII borders while preserving the puzzle's row boundaries.
    rows = [line for line in stripped.splitlines() if line.strip().strip("-+| \t")]
    if len(rows) == 1:
        cells = _parse_text_cells(rows[0], 81, "Board")
        return [cells[start : start + 9] for start in range(0, 81, 9)]
    if len(rows) != 9:
        raise ValueError(f"Expected exactly 9 rows, but found {len(rows)}.")

    return [_parse_text_cells(row, 9, f"Row {index}") for index, row in enumerate(rows, 1)]


def _parse_text_cells(text: str, width: int, label: str) -> list[int]:
    groups = re.findall(r"[^\s,|:()\[\]]+", text)
    # A row can contain three compact 3-cell boxes, such as 530 | 070 | 000.
    compact_boxes = (
        width == 9 and "," not in text and len(groups) == 3
        and all(len(group) == 3 for group in groups)
    )
    if len(groups) > 1 and not compact_boxes and any(len(group) != 1 for group in groups):
        raise ValueError(f"{label} contains an invalid cell group.")

    symbols = "".join(groups)
    for symbol in symbols:
        if symbol not in "0123456789._*":
            raise ValueError(f"Invalid character {symbol!r} in {label.lower()}.")
    if len(symbols) != width:
        raise ValueError(f"{label} must have exactly {width} cells, but found {len(symbols)}.")

    return [0 if symbol in "._*" else int(symbol) for symbol in symbols]


def format_board_text(board: Board, *, pretty: bool = False) -> str:
    """Serialize a 9x9 board either as 9 clean digit lines or an ASCII-boxed grid."""
    if not validate_board_shape_and_values(board):
        raise ValueError("Cannot format an invalid board.")

    if not pretty:
        return "\n".join("".join(str(cell) for cell in row) for row in board)

    lines: list[str] = []
    for r, row in enumerate(board):
        if r in (3, 6):
            lines.append("------+-------+------")
        chunks = [
            " ".join(str(d) if d != 0 else "." for d in row[c : c + 3])
            for c in range(0, 9, 3)
        ]
        lines.append(" | ".join(chunks))
    return "\n".join(lines)


def format_board_compact(board: Board) -> str:
    """Serialize a 9x9 board as an 81-character single-line string."""
    if not validate_board_shape_and_values(board):
        raise ValueError("Cannot format an invalid board.")
    return "".join(str(cell) for row in board for cell in row)
