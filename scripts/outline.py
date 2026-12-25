"""Build Victoria's outline from locality polygons: edges used by exactly one locality are on the
outside (state border or coast); chaining them gives the outline."""
from collections import Counter, defaultdict


def outer_edges(rings, digits=6):
    """rings: closed rings of (x, y). Returns the set of edges (frozenset of 2 points) used once."""
    count = Counter()
    for ring in rings:
        pts = [(round(x, digits), round(y, digits)) for x, y in ring]
        for a, b in zip(pts, pts[1:]):
            if a != b:
                count[frozenset((a, b))] += 1
    return {e for e, n in count.items() if n == 1}


def chain_edges(edges):
    """Join edges into lines (closed rings where possible)."""
    adj = defaultdict(list)
    for e in edges:
        a, b = tuple(e)
        adj[a].append(b)
        adj[b].append(a)
    used = set()
    lines = []
    # Start at loose ends first (open chains), then remaining loops.
    starts = [p for p, nb in adj.items() if len(nb) % 2 == 1] + list(adj)
    for start in starts:
        while any(frozenset((start, n)) not in used for n in adj[start]):
            line = [start]
            cur = start
            while True:
                nxt = next((n for n in adj[cur] if frozenset((cur, n)) not in used), None)
                if nxt is None:
                    break
                used.add(frozenset((cur, nxt)))
                line.append(nxt)
                cur = nxt
                if cur == start:
                    break
            if len(line) > 1:
                lines.append(line)
    return lines
