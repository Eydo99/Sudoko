from typing import TypeGuard


#alias to be used for the board structure
Board=list[list[int]]

#create an empty board.(empty cells are indicated by 0's)
def empty_board() -> Board:
    return [[0] * 9 for _ in range(9)]

# Check that the board is a 9×9 list of lists of integers from 0 to 9.
def validate_board_shape_and_values(board: object) -> TypeGuard[Board]:

    #check that the board structure is a list and has exactly 9 rows
    if not isinstance(board, list) or len(board) != 9:
        return False

    for row in board:

        #for every row,check that it's a list and that it has exactly 9 cols
        if not isinstance(row, list) or len(row) != 9:
            return False

        #check that all cells are int and that they range from 0 to 9
        if any(type(cell) is not int or not 0 <= cell <= 9 for cell in row):
            return False

    #board is structurally correct
    return True
