# SPDX-License-Identifier: Apache-2.0
"""Static issue-to-issue cycle ranges for canonical PinSeq24 machine words.

Only successful instruction execution is in scope. Conditional edges are
conservative. A missing environment assumption cannot yield a fixed deadline.
"""
from collections import defaultdict, deque
from dataclasses import dataclass


class TimingError(ValueError):
    """Malformed or unsatisfied timing contract."""


class VariableTime(TimingError):
    """No fixed schedule can be certified by this analysis."""


@dataclass(frozen=True)
class Analysis:
    ranges: dict       # endpoint PC -> (minimum, maximum), both inclusive
    visited: frozenset # PCs executed before reaching any endpoint


def clocks(word, matched=False):
    """Length at issue, or at the successful sample of a matched WAIT."""
    op = word >> 19
    if op == 10 and not matched:
        raise VariableTime("WAIT latency depends on the input")
    if op in (17, 18) and word & 1:
        raise VariableTime("blocking FIFO latency depends on availability")
    if op in (1, 6, 7, 10):
        return (word & 0xfff) + 1
    if 2 <= op <= 5:
        return (word & 7) + 1
    if op == 8:
        return (word & 0xffff) + 1
    if op > 19:
        raise TimingError("unknown opcode")
    return 1


def successors(pc, word, count=None):
    """Return the conservative next (PC, loop-count) states of a legal word."""
    op, seq = word >> 19, pc + 1
    if op == 0:
        return ()
    if op == 11:  # COUNT
        return ((seq, word & 255),)
    if op == 12:  # LOOP always costs one clock, including the final exit
        if count is None:
            return ((word & 127, None), (seq, 0))
        if count == 0:
            raise TimingError(f"PC {pc} would trap on LOOP with count zero")
        return ((word & 127 if count > 1 else seq, count-1),)
    if op == 14:  # BR
        taken = (word & 127, count)
        return (taken,) if ((word >> 13) & 7) == 0 else (taken, (seq, count))
    if op in (16, 19):  # BGEW uses its opcode to encode target bit 6
        target = (word & 63) | (64 if op == 19 else 0)
        taken = (target, count)
        return (taken,) if ((word >> 6) & 8191) == 0 else (taken, (seq, count))
    return ((seq, count),)


def analyze(words, start, stops, *, matched=False):
    """Execute start, stop BEFORE the next issue of any stop, including a return.

    Expand constant COUNT state, then propagate min/max costs in topological
    order. No sampling, guessed trip count or path enumeration limit is used.
    """
    stops = frozenset(stops)
    if not stops or any(not 0 <= pc < len(words) for pc in stops | {start}):
        raise TimingError("missing or out-of-range start/stop")
    if matched and words[start] >> 19 != 10:
        raise TimingError("@ requires a WAIT anchor")
    root = (start, None)
    todo, graph, indegree = [root], {}, defaultdict(int)
    while todo:
        state = todo.pop()
        if state in graph:
            continue
        pc, count = state
        word = words[pc]
        try:
            cost = clocks(word, matched and state == root)
        except VariableTime as exc:
            raise VariableTime(f"PC {pc} {exc}") from exc
        nxt = set(successors(pc, word, count))
        if not nxt:
            raise TimingError(f"HALT at PC {pc} before a declared endpoint")
        graph[state] = (cost, nxt)
        for dest in nxt:
            if dest[0] >= len(words):
                raise TimingError(f"PC {pc} can fall outside the loaded image")
            if dest[0] not in stops:
                indegree[dest] += 1
                todo.append(dest)

    def merge(table, key, lo, hi):
        a, b = table.get(key, (lo, hi))
        table[key] = (min(a, lo), max(b, hi))

    ready = deque(n for n in graph if not indegree[n])
    arrivals, result = {root: (0, 0)}, {}
    done = 0
    while ready:
        state = ready.popleft()
        done += 1
        lo, hi = arrivals[state]
        cost, nxt = graph[state]
        for dest in nxt:
            if dest[0] in stops:
                merge(result, dest[0], lo+cost, hi+cost)
            else:
                merge(arrivals, dest, lo+cost, hi+cost)
                indegree[dest] -= 1
                if not indegree[dest]:
                    ready.append(dest)
    if done != len(graph):
        raise VariableTime("unresolved control-flow cycle or unknown loop count")
    missing = stops - result.keys()
    if missing:
        raise TimingError(f"unreachable endpoint PCs {sorted(missing)}")
    return Analysis(result, frozenset(pc for pc, _ in graph))
