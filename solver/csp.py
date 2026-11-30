from model.board import Board, empty_board
from model.constraints import PEERS, Cell


#arc is just a constraint between 2 variables which is represented here as a tuple of pair of cells
Arc = tuple[Cell, Cell]
Domains = dict[Cell, set[int]]


#An arc (source, target) tells AC-3 to revise the source against the target.
ARCS: tuple[Arc, ...] = tuple(

    #for each cell,get its peers,sort them and then build an arc between this cell and each of its peers
    (cell, peer)
    for cell, peers in PEERS.items()
    for peer in sorted(peers)
)


#Build one mutable candidate set per cell on a structurally valid board.
#creates a candidate set for each of the 81 cells
def initialize_domains(board: Board) -> Domains:

    #create an empty domain dict keyed by the cell and its value will be the domain of this cell
    domains: Domains = {}

    for row, values in enumerate(board):
        for col, digit in enumerate(values):

            #for each cell,if it's already filled then the filled digit will be its domain
            #if blank then its domain will be all valid digits that range between 1 and 9
            domains[(row, col)] = {digit} if digit != 0 else set(range(1, 10))

    #return the domain dict
    return domains


#Build a board from singleton domains and leave unresolved cells blank.
def domains_to_board(domains: Domains) -> Board:

    #generate an empty board
    board = empty_board()

    #loop over each cell with its domain values
    for (row, col), candidates in domains.items():

        #check if cell has no candidates
        if not candidates:
            raise ValueError(f"Cell {(row, col)} has an empty domain.")

        #if a cell has only a singleton domain then assign that value to the board cell
        if len(candidates) == 1:
            board[row][col] = next(iter(candidates))

    #return board after assigning the singleton domain cells with their value and leaving the multicandidate cells blank
    return board
