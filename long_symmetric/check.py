"""Cross-check orbit enumeration, P2 population equivalence, and RTL test data."""
from collections import Counter
from itertools import combinations
from pathlib import Path
import argparse


def step(live):
    neighbors = Counter((x+dx,y+dy) for x,y in live for dx in (-1,0,1)
                        for dy in (-1,0,1) if dx or dy)
    return {p for p,n in neighbors.items() if n==3 or (n==2 and p in live)}


def transpose(seed):
    return sum(((seed >> (5*y+x)) & 1) << (5*x+y) for x in range(5) for y in range(5))


def seeds(upper,lower,lane):
    d = lane ^ (upper&31) ^ (upper>>5) ^ (lower&31) ^ (lower>>5)
    s = sum(((d>>i)&1) << (6*i) for i in range(5))
    for k,(i,j) in enumerate(combinations(range(5),2)):
        s |= ((upper>>k)&1) << (5*i+j)
        s |= ((lower>>k)&1) << (5*j+i)
    return {s,transpose(s)}


def hit(seed,t):
    board = {(5+i%5,5+i//5) for i in range(25) if (seed>>i)&1}
    ref = board if t==0 else None
    for g in range(1,t+3):
        board = step(board)
        if any(x in (0,15) or y in (0,15) for x,y in board): return False
        if g==t: ref=board
        if g==t+1 and ref==board: return False
    return ref==board and len(board)==3


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,help="write expected captured IDs for a single RTL lane")
    p.add_argument("--last",type=int,default=31)
    p.add_argument("--lane",type=int,default=7)
    p.add_argument("--horizon",type=int,default=8)
    p.add_argument("--limit",type=int,default=1<<25)
    args=p.parse_args()
    blinkers=0
    for triple in combinations([(x,y) for x in range(3) for y in range(3)],3):
        a=set(triple);b=step(a)
        if a!=b and step(b)==a:
            assert len(b)==3
            blinkers+=1
    assert blinkers==6
    # 32 lane IDs permute all diagonal bit strings in each orbit group.
    domain=set()
    for u in range(32):
        for l in range(u+1):
            for n in range(32):
                pair=seeds(u,l,n)
                assert domain.isdisjoint(pair) and len(pair)==(1 if u==l else 2)
                domain.update(pair)
    assert len(domain)==32**3
    if args.output:
        expected=sorted(s for u in range(args.last+1) for l in range(u+1)
                        for s in seeds(u,l,args.lane) if s<args.limit and hit(s,args.horizon))
        args.output.write_text(f"{args.limit} {args.horizon}\n"+"".join(f"{s}\n" for s in expected))
        print(f"lane {args.lane}, {len(expected)} hits, checksum {sum(expected)}")


if __name__=="__main__": main()
