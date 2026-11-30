from collections.abc import Iterable
from random import Random

from model.board import Board
from model.constraints import PEERS, Cell, conflicting_peers

#Return the digits that can be placed in a blank cell under Sudoku rules.
#this is different from initial domain as this is the current domain of that cell right now under backtracking
#from the digits already places in its row,col or box
def legal_candidates(board: Board, cell: Cell) -> set[int]:
    return {digit for digit in range(1, 10) if not conflicting_peers(board, cell, digit)}

#Return the first blank with the fewest candidates, or None if full.
def select_unassigned_var(board: Board) -> tuple[Cell, set[int]] | None:

    #for each blank cell,get its legal candidates
    blank_candidates = (
        ((row, col), legal_candidates(board, (row, col)))
        for row, values in enumerate(board)
        for col, digit in enumerate(values)
        #skip filled cells
        if digit == 0
    )

    #return the next unassigned variable using MRV
    return select_mrv(blank_candidates)


#Pick the fewest remaining candidates, breaking ties in row order.
def select_mrv(cells: Iterable[tuple[Cell, set[int]]]) -> tuple[Cell, set[int]] | None:

    #variable to store the cell that applies the MRV
    best: tuple[Cell, set[int]] | None = None

    for cell, candidates in cells:

        #if it has no candidates then return an empty set
        if not candidates:
            return cell, candidates

        #if the current cell has fewer candidates than the current best cell,update the best
        if best is None or (len(candidates), cell) < (len(best[1]), best[0]):
            best = cell, candidates

    #returning none means that board is empty
    return best

#Try digits that eliminate the fewest peer candidates first.
def order_domain_values(board: Board, cell: Cell, candidates: set[int], *, rng: Random | None = None) -> list[int]:

    #zero or one candidates has no choice to select from
    if len(candidates) <= 1:
        return list(candidates)

    #for each blank peer of the cell,get its legal candidates
    peer_domains = [
        legal_candidates(board, (row, col))
        for row, col in PEERS[cell]
        if board[row][col] == 0
    ]

    #return sorted candidates by LCV
    return rank_candidates(candidates, peer_domains, rng=rng)


#Rank digits by how many peer domains would lose them.
def rank_candidates(candidates: set[int], peer_domains: list[set[int]], *, rng: Random | None = None) -> list[int]:

    #sort the candidates
    ordered = sorted(candidates)

    #if this is a random generated board then shuffle the candidates
    if rng is not None:
        rng.shuffle(ordered)

    #The stable sort keeps the starting order among digits with the same LCV score.
    ordered.sort(key=lambda digit: sum(digit in domain for domain in peer_domains))
    return ordered

#Solve a structurally valid, conflict-free board without changing it.
def backtracking_search(board: Board, *, rng: Random | None = None) -> Board | None:

    #take a copy of board and solve it and not modify the original board
    working_board = [row.copy() for row in board]

    #if board is solvable,then return the solved board
    if _backtrack(working_board, rng):
        return working_board

    #return none if board isn't solvable
    return None

#helper function to make the backtracking
def _backtrack(board: Board, rng: Random | None = None) -> bool:

    #select the next blank cell using the MRV heuristic
    selection = select_unassigned_var(board)

    #none means that the board is full and complete
    if selection is None:
        return True

    #assign the chosen blank cell and it candidates
    (row, col), candidates = selection

    #loop over the candidate values of chosen cell but sorted using the LCV heuristic
    for digit in order_domain_values(board, (row, col), candidates, rng=rng):

        #do:put that digit in the blank cell
        board[row][col] = digit

        #recurse:try completing the board after this assignment
        if _backtrack(board, rng):
            return True

        #undo:if that assignment result in unsolvable board.undo this assignment
        board[row][col] = 0

    #if board is unsolvable return none
    return False
