"""Check every exact midpoint bucket against independently evolved seeds."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path

import numpy as np

from transfer.benchmark import INT
from transfer.check import brute
from transfer.marginal import session,table
from transfer.seam import encode


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--board",action="store_true")
    ap.add_argument("--output",type=Path)
    args=ap.parse_args()
    report=[]
    for rule in ("B3/S23",INT,"B/S012345678"):
        for w,h in ((1,1),(2,3),(3,2),(3,3)):
            for p,s in ((1,False),(2,False),(2,True)):
                seeds=brute(rule,w,h,p,s)
                first=(max(w,h)+2)//2-2
                coords=[(x,y) for y in range(h) for x in range(w)
                        if first<=(x if w>h else y)<=first+1]
                queries=[(0,0)]
                expect=[len(seeds)]
                labels=[sum(((seed>>(y*w+x))&1)<<k for k,(x,y) in enumerate(coords)) for seed in seeds]
                for i in range(1<<len(coords)):
                    spec={"on":[],"off":[]}
                    for k,cell in enumerate(coords):
                        spec["on" if (i>>k)&1 else "off"].append(cell)
                    queries.append(encode(w,h,spec))
                    expect.append(labels.count(i))
                values=table(rule,w,h,p,s)
                def address(on):
                    a,b=on>>10,on&255
                    return ((a>>1)<<9)|((b>>1)<<2)|((a&1)<<1)|(b&1)
                # The missing midpoint row in 1x1 is the dead exterior.
                got=[int(values.sum())]+[int(values[address(on)]) for on,off in queries[1:]]
                if got!=expect:raise RuntimeError((rule,w,h,p,s,"histogram",got,expect))
                holder=session(rule,w,h,p,s) if args.board else nullcontext(None)
                with holder as run:
                    if run:
                        out,ticks=run(np.array(queries,dtype="u4"))
                        if out.tolist()!=expect:raise RuntimeError((rule,w,h,p,s,"PL"))
                        for bad in ((1,1),(1<<(10+min(w,h)),0)):
                            try:run(np.array([bad],dtype="u4"))
                            except ValueError:pass
                            else:raise RuntimeError("invalid masks accepted")
                        if run(np.zeros((1,2),dtype="u4"))[0][0]!=len(seeds):
                            raise RuntimeError("incorrect after failed request")
                report.append(dict(rule=rule,width=w,height=h,period=p,statorless=s,
                                   seeds=len(seeds),queries=len(queries)))
    if args.output:args.output.write_text(json.dumps(report,indent=2)+"\n")
    print(len(report),"sessions,",sum(i["queries"] for i in report),"verified counts")

if __name__=="__main__":
    main()
