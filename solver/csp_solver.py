from collections.abc import Iterator
from dataclasses import dataclass
from itertools import count

from model.board import Board, validate_board_shape_and_values
from model.constraints import PEERS

from .ac3 import ac3
from .backtracking import rank_candidates, select_mrv
from .csp import Domains, domains_to_board, initialize_domains
from .trace import (
    ROOT_BRANCH,
    ArcLogSink,
    Backtracked,
    GuessMade,
    SolveFinished,
    SolveStarted,
    SolveStatus,
    TraceSink,
)


#Solve a Sudoku board with AC-3 inference without changing the input.
def solve_with_ac3(board: object,*,emit: TraceSink | None = None,arc_log: ArcLogSink | None = None,) -> Board | None:

    #check the structure of board and its values
    if not validate_board_shape_and_values(board):
        return None

    #record a snapshot of initial board
    if emit is not None:
        emit(SolveStarted(tuple(map(tuple, board))))

    #build the domains dict keyed by each cell with its domain values
    domains = initialize_domains(board)

    #create the step counter
    step_counter = count(1) if arc_log is not None else None


    solution = None

    #run ac_3 on the domains dict.if it returns false,then that means one of the cells will have an empty domain
    #which means that the board is unsolvable
    if ac3(domains, emit=emit, arc_log=arc_log, step_counter=step_counter):

        #after finishing ac3 and shrinking the cells' domains.start the bts
        solution = _backtrack_with_inference(domains,ROOT_BRANCH,count(ROOT_BRANCH + 1),emit,arc_log,step_counter)

    #if ac-3 found a failure record the search as finished
    if solution is None and emit is not None:
        emit(SolveFinished(ROOT_BRANCH, None))

    return solution


def _backtrack_with_inference(domains: Domains,branch_id: int,branch_ids: Iterator[int],emit: TraceSink | None,
                              arc_log: ArcLogSink | None = None,step_counter: Iterator[int] | None = None) -> Board | None:

    # MRV considers only cells that still have more than one candidate after AC-3.
    selection = select_mrv((cell, candidates) for cell, candidates in domains.items() if len(candidates) > 1)

    #none means board is complete and full so assign the singleton domains to the board
    if selection is None:
        solution = domains_to_board(domains)

        #record the branch_id with a snapshot of final board
        if emit is not None:
            emit(SolveFinished(branch_id, tuple(map(tuple, solution))))

        return solution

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

        #get the id of the next branch and record the guess
        guess_id = next(branch_ids)
        if emit is not None:
            emit(GuessMade(guess_id, branch_id, cell, digit))

        #starts by checking each peer against the guessed cell. Those peers can no longer contain the guessed digit.
        #If that forces another cell to a single digit,AC-3 can propagate further.
        if ac3(
            branch,
            arcs=((peer, cell) for peer in peers),
            emit=emit,
            arc_log=arc_log,
            step_counter=step_counter,
            branch_id=guess_id,
        ):

            #If propagation succeeds,recurse using the reduced branch.
            solution = _backtrack_with_inference(
                branch,
                guess_id,
                branch_ids,
                emit,
                arc_log,
                step_counter,
            )

            #if there's a solution return it
            if solution is not None:
                return solution

        #If AC-3 or deeper search fails, close this branch and try the next digit.
        if emit is not None:
            emit(Backtracked(guess_id))

    #if no values in that cell's domain can complete a solution return none
    return None


@dataclass(frozen=True)
class PureAC3Result:
    status: SolveStatus
    board: Board | None
    domains: Domains | None

#Run AC-3 to a fixed point and return the resulting board and domains.
def solve_pure_ac3(board: object, *, emit: TraceSink | None = None, arc_log: ArcLogSink | None = None) -> PureAC3Result:

    #check the structure of board and its values
    if not validate_board_shape_and_values(board):
        return PureAC3Result(SolveStatus.INVALID_INPUT, None, None)

    #record a snapshot of initial board
    if emit is not None:
        emit(SolveStarted(tuple(map(tuple, board))))

    #set up the starting state
    step_counter = count(1) if arc_log is not None else None
    domains = initialize_domains(board)

    if not ac3(domains, emit=emit, arc_log=arc_log, step_counter=step_counter):
        # Keep the starting grid and the domains that show the contradiction.
        if emit is not None:
            emit(SolveFinished(ROOT_BRANCH, None, SolveStatus.CONTRADICTION))
        return PureAC3Result(SolveStatus.CONTRADICTION, [row.copy() for row in board], domains)

    #Write forced digits onto the grid
    updated_grid = domains_to_board(domains)

    #check if the board is complete or not
    all_filled = all(all(cell != 0 for cell in row) for row in updated_grid)

    status = SolveStatus.SOLVED if all_filled else SolveStatus.STALLED

    if emit is not None:
        solution = tuple(map(tuple, updated_grid)) if all_filled else None
        emit(SolveFinished(ROOT_BRANCH, solution, status))

    return PureAC3Result(status, updated_grid, domains)
