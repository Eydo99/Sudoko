import json
from dataclasses import dataclass
from enum import Enum
from random import Random

from model.board import Board, validate_board_shape_and_values
from solver.csp_solver import solve_pure_ac3_iterative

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
        description="Exact 38-clue Sudoku printed on Page 1 of Assignment 2 - Part B (41 forced by AC-3 + 2 pair choices).",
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
        description="26-clue board where AC-3 prunes domains heavily followed by light MAC branching.",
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
        description="24-clue board where pure AC-3 stalls at a partial grid and MAC search resolves branches.",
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
    """Generate a random solvable Sudoku puzzle calibrated to the requested difficulty.

    - EASY: ~38 clues, preferring boards solvable purely by AC-3 without guessing.
    - INTERMEDIATE: ~30 clues, solvable with AC-3 + light inference.
    - HARD: ~24 clues, preferring boards where pure AC-3 leaves multi-candidate cells
      so MAC backtracking search is demonstrated.
    """
    if rng is None:
        rng = Random()

    clues = difficulty.clue_count
    best_candidate: Board | None = None

    for _ in range(12):
        candidate = generate_puzzle(clues, rng=rng)
        best_candidate = candidate
        pure_solution, _, _ = solve_pure_ac3_iterative(candidate)

        if difficulty is Difficulty.EASY and pure_solution is not None:
            return candidate
        if difficulty is Difficulty.HARD and pure_solution is None:
            return candidate
        if difficulty is Difficulty.INTERMEDIATE:
            return candidate

    assert best_candidate is not None
    return best_candidate


def parse_board_text(text: str) -> Board:
    """Parse a user-supplied Sudoku board representation from flexible text formats.

    Accepted formats:
    - JSON 9x9 array of integers: [[5, 3, 0, ...], ...]
    - 81-character string using digits 1..9 and 0 / . / _ / * for empty cells
    - 9-row grid (with optional spaces, commas, or ASCII | + - box separators)
    """
    stripped = text.strip()
    if not stripped:
        raise ValueError("Board input is empty. Paste 81 digits/dots or 9 rows.")

    # Try JSON array first when bracketed
    if stripped.startswith("[") and stripped.endswith("]"):
        try:
            parsed = json.loads(stripped)
            if validate_board_shape_and_values(parsed):
                return [[ int(cell) for cell in row ] for row in parsed]
        except json.JSONDecodeError:
            pass

    # Extract cell tokens across lines while ignoring decorative ASCII borders
    tokens: list[int] = []
    for ch in stripped:
        if ch in "123456789":
            tokens.append(int(ch))
        elif ch in "0._*":
            tokens.append(0)
        elif ch.isspace() or ch in "|+-:,[]()":
            continue
        else:
            raise ValueError(
                f"Invalid character {ch!r} in board input. Use digits 1-9 and 0 or '.' for blanks."
            )

    if len(tokens) != 81:
        raise ValueError(
            f"Expected exactly 81 cells, but found {len(tokens)} cells in input."
        )

    return [tokens[row * 9 : (row + 1) * 9] for row in range(9)]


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
