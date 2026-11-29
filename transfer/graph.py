"""Build and minimize bounded-width row transfers. No search height enters compilation."""
from collections import Counter
from functools import lru_cache

from transfer.rules import truth


@lru_cache(maxsize=8)
def compile_graph(rule, width, period=1, statorless=False, keep_paths=False, keep_tags=False):
    if period not in (1,2) or not isinstance(width,int) or width < 1:
        raise ValueError("expected a positive width and period 1 or 2")
    if statorless and period!=2:
        raise ValueError("statorless transfers require period two")
    table = truth(rule)
    if table[0]:
        raise ValueError("B0 requires a changing exterior and is outside this transfer model")
    symbols = (0,3) if period==1 else ((0,1,2) if statorless else (0,1,2,3))
    base = len(symbols)
    nr = base**width
    if nr > (6561 if statorless else 1024):
        raise ValueError("transfer row alphabet exceeds the compiler capacity")
    phases = []
    for row in range(nr):
        a = b = 0
        for x in range(width):
            row, digit = divmod(row,base)
            v = symbols[digit]
            a |= (v&1)<<x
            b |= (v>>1)<<x
        phases.append((a,b))
    # For each phase, test all possible lower rows in a single arbitrary-width
    # bitset. Include both outside columns to prevent births outside the box.
    columns = range(width+2)
    slices = [[[(v<<2 >> x)&7 for x in columns] for v in pair] for pair in phases]
    options = []
    for p in range(period):
        at = []
        for x in columns:
            masks = [0]*8
            for c,parts in enumerate(slices):
                masks[parts[p][x]] |= 1 << c
            at.append([sum(masks[k] for k in range(8) if table[(k<<6)|upper_middle]==want)
                       for want in (0,1) for upper_middle in range(64)])
        options.append(at)
    pairs = [0]
    reached = {0}
    edges = {}
    edge_count = 0
    for pair in pairs:
        a,b = divmod(pair,nr)
        legal = (1<<nr)-1
        for p in range(period):
            for x,options_x in enumerate(options[p]):
                target = (slices[b][1-p][x]>>1)&1
                key = (target<<6) | (slices[b][p][x]<<3) | slices[a][p][x]
                legal &= options_x[key]
                if not legal: break
            if not legal: break
        out = []
        while legal:
            bit = legal & -legal
            nxt = b*nr + bit.bit_length()-1
            out.append(nxt)
            if nxt not in reached:
                reached.add(nxt)
                pairs.append(nxt)
            legal ^= bit
        edges[pair] = out
        edge_count += len(out)
        if len(pairs)>200000 or edge_count>2400000:
            raise ValueError("transfer graph exceeds the compiler memory budget")
    # Vertical reflection reverses every path and swaps the pair. Keep only
    # states on a path from (0,0) back to (0,0).
    live = {k for k in pairs if (k%nr)*nr+k//nr in reached}
    nodes = [k for k in pairs if k in live]
    adj = {k:[v for v in edges[k] if v in live] for k in nodes}
    # Initial terminal colors distinguish the empty pair. Refinement preserves
    # the number of continuations to it for *every* remaining height.
    color = {k:int(k!=0) for k in nodes}
    ncolors = len(set(color.values()))
    while True:
        ids, new, rows = {}, {}, []
        for k in nodes:
            counts = tuple(sorted(Counter(color[v] for v in adj[k]).items()))
            key = color[k], counts
            if key not in ids:
                ids[key] = len(rows)
                rows.append(counts)
            new[k] = ids[key]
        if new==color:
            break
        color = new
        ncolors = len(rows)
    reflection = [(color[k],color[(k%nr)*nr+k//nr]) for k in nodes]
    result = dict(rows=rows, root=color[0], states=len(nodes), reachable=len(reached),
                  edges=sum(map(len,adj.values())), colors=ncolors, reflection=reflection)
    if keep_tags:
        result["tags"]=[phases[k//nr][0]<<10 | phases[k%nr][0] for k in nodes]
    if keep_paths:
        result.update(adjacency=adj, phases=phases)
    return result


def walks(graph, height):
    root = graph["root"]
    counts = [int(i==root) for i in range(len(graph["rows"]))]
    for _ in range(height+2):
        counts = [sum(counts[col]*weight for col,weight in row) for row in graph["rows"]]
    return counts[root]


def append_rows(operations,rows):
    for row in rows:
        for i in range(0,len(row),2):
            col,w = row[i]
            if w >= 2048:
                raise ValueError("transfer multiplicity exceeds the 11-bit edge field")
            word = col | (w<<15)
            if i+1<len(row):
                col,w = row[i+1]
                if w >= 2048:
                    raise ValueError("transfer multiplicity exceeds the 11-bit edge field")
                word |= (col | (w<<15))<<32
            if i+2>=len(row):
                word |= 1<<63
            operations.append(word)


def program(graph):
    from array import array
    operations = array("Q")
    append_rows(operations,graph["rows"])
    # The DDR reader uses aligned, sixteen-beat, 64-bit INCR bursts.
    pad = 1<<62
    operations.extend([pad]*(-len(operations)%16))
    split = len(operations)
    operations.extend(a | b<<32 for a,b in graph["reflection"])
    operations.extend([pad]*(-len(operations)%16))
    return operations,split
