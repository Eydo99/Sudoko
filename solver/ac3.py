from collections import deque
from collections.abc import Iterable

from model.constraints import PEERS, Cell

from .csp import ARCS, Arc, Domains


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
def ac3(domains: Domains, *, arcs: Iterable[Arc] = ARCS) -> bool:

    #if any of the cells have no domain values then board is unsolvable
    if any(not domain for domain in domains.values()):
        return False

    # Start with every arc by default, or the affected arcs after an assignment.
    queue = deque(arcs)

    while queue:

        #take an arc (A, B) from the front of dequeue
        source, target = queue.popleft()

        #if revision doesn't result in any shrinkage of A then skip it
        if not revise(domains, source, target):
            continue

        #If A loses every candidate,return False.The current branch has a contradiction.
        if not domains[source]:
            return False

        #If A shrinks and still has candidates,
        #requeue (C, A),for every other peer C of A. Those peers may have relied on a candidate that A just lost.
        queue.extend((peer, source) for peer in sorted(PEERS[source]) if peer != target)

    #f the queue empties, return True,Propagation is complete, and some cells may still have multiple candidates.
    return True
