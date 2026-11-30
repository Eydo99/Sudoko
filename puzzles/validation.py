from enum import Enum, auto

from model.board import validate_board_shape_and_values
from model.constraints import has_conflicts
from solver.backtracking import backtracking_search

#Enum that indicates the status of puzzle
class PuzzleStatus(Enum):
    INVALID_STRUCTURE = auto()
    CONFLICTING_GIVENS = auto()
    UNSOLVABLE = auto()
    SOLVABLE = auto()


#Check an entered board and report the first validation failure.
def validate_puzzle(board: object) -> PuzzleStatus:

    #check Board structure.Is it a 9×9 grid with integers from 0 to 9?
    if not validate_board_shape_and_values(board):
        return PuzzleStatus.INVALID_STRUCTURE

    #check Sudoku rules.Do any of the given digits repeat in a row, column, or box?
    if has_conflicts(board):
        return PuzzleStatus.CONFLICTING_GIVENS

    #check Solvability.Can backtracking_search() complete the board while preserving the givens?
    if backtracking_search(board) is None:
        return PuzzleStatus.UNSOLVABLE

    #if all that checks pass then the puzzle is solvable
    return PuzzleStatus.SOLVABLE
