from collections import deque
from collections.abc import Iterable, Iterator
from itertools import count

from model.constraints import PEERS, Cell

from .csp import ARCS, Arc, Domains
from .trace import (
    ROOT_BRANCH,
    ArcCheckEntry,
    ArcLogSink,
    CandidatesRemoved,
    ContradictionFound,
    DigitForced,
    TraceSink,
)


#Remove unsupported candidates from the source and report whether it changed.
def revise(domains: Domains, source: Cell, target: Cell) -> bool:

    #get the current available domains for the source and target cells
    source_domain = domains[source]
    target_domain = domains[target]

    # for each candidate in source,check whether target has at least one different candidate
    unsupported = {
        digit
        for digit in source_domain
        if not any(digit != peer_digit for peer_digit in target_domain)
    }

    #remove source candidates that has no supports at target
    source_domain.difference_update(unsupported)

    #if there's at least one unsupported candidate then return True 
    return bool(unsupported)

#Reduce the domains in place and return False if a domain is empty.
def ac3(domains: Domains,*,arcs: Iterable[Arc] = ARCS,emit: TraceSink | None = None,arc_log: ArcLogSink | None = None,
        step_counter: Iterator[int] | None = None,branch_id: int = ROOT_BRANCH,) -> bool:

    #if any of the cells have no domain values then board is unsolvable
    for cell, domain in domains.items():
        if not domain:
            if emit is not None:
                emit(ContradictionFound(branch_id, cell))
            return False

    counter = step_counter if step_counter is not None else count(1)

    #Start with every arc by default, or the affected arcs after an assignment.
    queue: deque[Arc] = deque()

    #tracks which arcs are currently in the deque(pending arcs)
    in_queue: set[Arc] = set()


    for arc in arcs:

        #for each arc,if it isn't already inside the queue added to both
        if arc not in in_queue:
            queue.append(arc)
            in_queue.add(arc)

    while queue:

        #take an arc (A, B) from the front of dequeue
        source, target = queue.popleft()

        #once the arc is popped remove it from the set as it will be processed
        in_queue.discard((source, target))

        #record the source domain and save a copy from it if emit is true
        need_snapshot = emit is not None or arc_log is not None
        source_domain = domains[source]
        before = source_domain.copy() if need_snapshot else None
        target_snapshot = tuple(sorted(domains[target])) if arc_log is not None else ()

        #if revision doesn't result in any shrinkage of A then skip it
        if not revise(domains, source, target):
            if arc_log is not None and before is not None:
                unchanged = tuple(sorted(before))
                arc_log(
                    ArcCheckEntry(
                        step_index=next(counter),
                        branch_id=branch_id,
                        arc=(source, target),
                        source_before=unchanged,
                        target_domain=target_snapshot,
                        changed=False,
                        removed=(),
                        source_after=unchanged,
                        added_arcs=(),
                        queue_size_after=len(queue),
                    )
                )
            continue

        remaining = tuple(sorted(source_domain)) if need_snapshot else ()
        removed = tuple(sorted(before - source_domain)) if before is not None else ()

        #record the remaining candidates after revision and the removed candidates
        if emit is not None and before is not None:
            emit(CandidatesRemoved(branch_id, (source, target), removed, remaining))

            #if AC-3 left only one singleton domain record it
            if len(remaining) == 1:
                emit(DigitForced(branch_id, source, remaining[0]))

        #If A loses every candidate,return False.The current branch has a contradiction.
        if not source_domain:
            if arc_log is not None and before is not None:
                arc_log(
                    ArcCheckEntry(
                        step_index=next(counter),
                        branch_id=branch_id,
                        arc=(source, target),
                        source_before=tuple(sorted(before)),
                        target_domain=target_snapshot,
                        changed=True,
                        removed=removed,
                        source_after=(),
                        added_arcs=(),
                        queue_size_after=len(queue),
                    )
                )
            if emit is not None:
                emit(ContradictionFound(branch_id, source))
            return False

        #If A shrinks and still has candidates,
        #requeue (C, A),for every other peer C of A that are absent from the main queue.
        #Those peers may have relied on a candidate that A just lost.
        added_arcs: list[Arc] = []
        for peer in sorted(PEERS[source]):
            if peer != target:
                neighbor_arc = (peer, source)
                if neighbor_arc not in in_queue:
                    queue.append(neighbor_arc)
                    in_queue.add(neighbor_arc)
                    added_arcs.append(neighbor_arc)

        if arc_log is not None and before is not None:
            arc_log(
                ArcCheckEntry(
                    step_index=next(counter),
                    branch_id=branch_id,
                    arc=(source, target),
                    source_before=tuple(sorted(before)),
                    target_domain=target_snapshot,
                    changed=True,
                    removed=removed,
                    source_after=remaining,
                    added_arcs=tuple(added_arcs),
                    queue_size_after=len(queue),
                )
            )

    #f the queue empties, return True,Propagation is complete, and some cells may still have multiple candidates.
    return True
