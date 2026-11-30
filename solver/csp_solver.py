from model.board import Board, validate_board_shape_and_values
from model.constraints import PEERS

from .ac3 import ac3
from .backtracking import rank_candidates, select_mrv
from .csp import Domains, domains_to_board, initialize_domains


#Solve a Sudoku board with AC-3 inference without changing the input.
def solve_with_ac3(board: object) -> Board | None:

    #check the structure of board and its values
    if not validate_board_shape_and_values(board):
        return None

    #build the domains dict keyed by each cell with its domain values
    domains = initialize_domains(board)

    #run ac_3 on the domains dict.if it returns false,then that means one of the cells will have an empty domain
    #which means that the board is unsolvable
    if not ac3(domains):
        return None

    #after finishing ac3 and shrinking the cells' domains.start the bts
    return _backtrack_with_inference(domains)


def _backtrack_with_inference(domains: Domains) -> Board | None:

    # MRV considers only cells that still have more than one candidate after AC-3.
    selection = select_mrv((cell, candidates) for cell, candidates in domains.items() if len(candidates) > 1)

    #none means board is complete and full so assign the singleton domains to the board
    if selection is None:
        return domains_to_board(domains)

    #save the next unassigned variable and its candidate values
    cell, candidates = selection

    #get the peers of the selected cell
    peers = sorted(PEERS[cell])

    #save the domains of the cell's peer considering only peers with multicandidate domains
    peer_domains = [domains[peer] for peer in peers if len(domains[peer]) > 1]

    #loop over the digits sorted by LCV
    for digit in rank_candidates(candidates, peer_domains):

        #copies the domains dictionary and every candidate set inside it.
        #AC-3 can now remove candidates from branch without changing the parent’s domains.
        branch = {position: candidates.copy() for position, candidates in domains.items()}

        #make the guess
        branch[cell] = {digit}

        #starts by checking each peer against the guessed cell. Those peers can no longer contain the guessed digit.
        #If that forces another cell to a single digit,AC-3 can propagate further.
        if not ac3(branch, arcs=((peer, cell) for peer in peers)):
            #If AC-3 finds an empty domain,continue skips the rest of this attempt and tries the next digit.
            continue

        # If propagation succeeds,recurse using the reduced branch.
        solution = _backtrack_with_inference(branch)

        #if there's a solution return it
        if solution is not None:
            return solution

    #if no values in that cell's domain can complete a solution return none
    return None
