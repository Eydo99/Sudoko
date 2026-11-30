from .board import Board

#basic unit of the board configurations.it's just (row number,col number) 0-indexed
Cell = tuple[int, int]

#unit is one complete row, column, or 3×3 box. It contains nine cells,
# and each digit from 1 to 9 must appear exactly once when the unit is filled.
Unit = tuple[Cell, ...]

#rows are multiple units(rows)
#Rows keep the row index fixed and vary the column index.
#9 rows
ROWS: tuple[Unit, ...] = tuple(
    tuple((row, col) for col in range(9))
    for row in range(9)
)

#cols are multiple units(cols)
#Columns keep the column index fixed and vary the row index.
#9 cols
COLUMNS: tuple[Unit, ...] = tuple(
    tuple((row, col) for row in range(9))
    for col in range(9)
)


#boxes are multiple units(boxs)
#9 boxes
BOXES: tuple[Unit, ...] = tuple(

    #For each corner, we take three rows and three columns.
    tuple(
        (row, col)
        for row in range(start_row, start_row + 3)
        for col in range(start_col, start_col + 3)
    )

    #Boxes start at row 0, 3, or 6 and column 0, 3, or 6
    for start_row in range(0, 9, 3)
    for start_col in range(0, 9, 3)
)

#total no of units will be the rows' units,cols' units and boxs' units
#27 total units
UNITS = ROWS + COLUMNS + BOXES



#build a dict keyed by each cell and its relating cells to build the constraints
def _build_peers() -> dict[Cell, frozenset[Cell]]:

    #create the skeleton of dictionary which will be the keyed by the cell and its value will be
    # a set containing all its peers
    peers: dict[Cell, set[Cell]] = {cell: set() for row in ROWS for cell in row}

    #Sets merge overlaps between a cell's row, column, and box.
    #visit every row,col,bos
    for unit in UNITS:

        #visit each of its nine cells
        for cell in unit:

            #Add all nine coordinates to this cell's set
            peers[cell].update(unit)

            #Remove the cell's own coordinate
            peers[cell].discard(cell)

    return {cell: frozenset(neighbors) for cell, neighbors in peers.items()}


PEERS: dict[Cell, frozenset[Cell]] = _build_peers()

#Return peers with the proposed digit on a structurally valid board.
#An empty set means the move follows Sudoku’s row, column, and box rules.
def conflicting_peers(board: Board, cell: Cell, digit: int) -> set[Cell]:

    #if proposed digit to put is 0 then nothing conflicts with it as it means blank
    if digit == 0:
        return set()

    #returns the coordinates that conflict with a proposed digit
    return {(row, col) for row, col in PEERS[cell] if board[row][col] == digit}

#Check a structurally valid board for repeated digits in any unit.
def has_conflicts(board: Board) -> bool:

    #loop over each cell
    for row, col in PEERS:

        #get the digit inside the cell
        digit = board[row][col]

        #if cell isn't blank and no conflicting cells with any of its peers then  no conflicts
        if digit != 0 and conflicting_peers(board, (row, col), digit):
            return True

    #board is not valid
    return False
