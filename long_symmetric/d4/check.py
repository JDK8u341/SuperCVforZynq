"""Independent per-orientation guarded reference for the D4 lane testbench."""
from collections import Counter
from pathlib import Path
import argparse

from geometry import classes,RING,FREE,transform


def hit(seed,t):
    board={(5+i%5,5+i//5) for i in range(25) if (seed>>i)&1}
    older=prev=None
    for g in range(t+3):
        if any(x in (0,15) or y in (0,15) for x,y in board):return False
        if board==prev:return False
        if board==older:
            return len(board if (t&1)==(g&1) else prev)==3
        ns=Counter((x+dx,y+dy) for x,y in board for dx in (-1,0,1)
                   for dy in (-1,0,1) if dx or dy)
        older,prev,board=prev,board,{p for p,n in ns.items() if n==3 or (n==2 and p in board)}
    return False


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--limit",type=int,default=1<<25)
    p.add_argument("--horizon",type=int,default=256)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    ids=set();hits=[];mixed=0
    for k,(ring,mask) in enumerate(classes()):
        for c in range(8):
            value=(c<<5)|(7^(c&31)^(c>>5)^(k&31))
            seed=sum(((value>>i)&1)<<pos for i,pos in enumerate(FREE)) | sum(((ring>>i)&1)<<pos for i,pos in enumerate(RING))
            outcomes=set()
            for g in range(8):
                if not ((mask>>g)&1):continue
                s=sum(((seed>>i)&1)<<transform(i,g) for i in range(25))
                assert s not in ids
                ids.add(s)
                ok=hit(s,args.horizon)
                outcomes.add(ok)
                if ok and s<args.limit:hits.append(s)
            mixed+=len(outcomes)>1
    args.output.write_text(f"{args.limit} {args.horizon}\n"+"".join(f"{s}\n" for s in sorted(hits)))
    print(f"D4 lane 7, {len(ids)} distinct seeds, {len(hits)} hits, sum {sum(hits)}, "
          f"{mixed} groups with different outcomes across orientations")


if __name__=="__main__":main()
