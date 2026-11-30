from model.board import Board
from model.constraints import PEERS, Cell


#arc is just a constraint between 2 variables which is represented here as a tuple of pair of cells
Arc = tuple[Cell, Cell]


#An arc (source, target) tells AC-3 to revise the source against the target.
ARCS: tuple[Arc, ...] = tuple(

    #for each cell,get its peers,sort them and then build an arc between this cell and each of its peers
    (cell, peer)
    for cell, peers in PEERS.items()
    for peer in sorted(peers)
)


#Build one mutable candidate set per cell on a structurally valid board.
#creates a candidate set for each of the 81 cells
def initialize_domains(board: Board) -> dict[Cell, set[int]]:

    #create an empty domain dict keyed by the cell and its value will be the domain of this cell
    domains: dict[Cell, set[int]] = {}

    for row, values in enumerate(board):
        for col, digit in enumerate(values):

            #for each cell,if it's already filled then the filled digit will be its domain
            #if blank then its domain will be all valid digits that range between 1 and 9
            domains[(row, col)] = {digit} if digit != 0 else set(range(1, 10))

    #return the domain dict
    return domains
