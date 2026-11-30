from random import Random

from model.board import Board, empty_board
from solver.backtracking import backtracking_search

#Use randomized backtracking to generate a full Sudoku solution.
def generate_completed_board(rng: Random | None = None) -> Board:

    #if no external rng is passed to the function then take an object from random
    if rng is None:
        rng = Random()

    #generate a random board and solve it using backtracking
    board = backtracking_search(empty_board(), rng=rng)

    #if that board is not solvable which is impossible
    if board is None:
        raise RuntimeError("Backtracking could not complete an empty Sudoku board.")

    #return the completed random generated board
    return board


#Generate a solvable Sudoku puzzle with exactly clue_count givens.
def generate_puzzle(clue_count: int, rng: Random | None = None) -> Board:

    #the # of clues must be an int
    if type(clue_count) is not int:
        raise TypeError("clue_count must be an integer.")

    #the clues can be between 0 and 81
    if not 0 <= clue_count <= 81:
        raise ValueError("clue_count must be between 0 and 81.")

    #if no external rng is passed to the function then take an object from random
    if rng is None:
        rng = Random()

    #generate the complete board using the random number generator
    solution = generate_completed_board(rng)

    #generate an empty board
    puzzle = empty_board()

    #just keep clue_count cells filled in the empty board and those positions are randomly chosen
    for position in rng.sample(range(81), clue_count):

        #get the coordinates of that position (position=row*9+col)
        row, col = divmod(position, 9)

        #fill that coordinate in empty board with corresponding coordinate from completed board
        puzzle[row][col] = solution[row][col]

    #return the puzzle after leaving only clue_count position and the rest blank
    return puzzle
