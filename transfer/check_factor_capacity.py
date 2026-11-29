"""Exercise a two-pin template that exceeds one 32K bank before partitioning."""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from transfer.benchmark import INT
from transfer.graph import compile_graph
from transfer.layered import bitfile,fixed_rows,schedule,FrontierCapacityError
from transfer.pack import write_factored_tree
from transfer.search import session

W=H=8
SPEC={"on":[[2,2]],"off":[[6,5]]}


def unrestricted(masks):
    graph=compile_graph(INT,W,keep_paths=True)
    nr=len(graph["phases"])
    counts={0:1}
    for y in range(H+2):
        on,off=masks[y] if y<H else (0,0)
        following={}
        for k,value in counts.items():
            for n in graph["adjacency"][k]:
                row=n%nr
                if row&on==on and not row&off:
                    following[n]=following.get(n,0)+value
        counts=following
    return counts.get(0,0)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--board",action="store_true")
    p.add_argument("--reference",type=Path)
    args=p.parse_args()
    masks=fixed_rows(SPEC,W,H)
    if args.board:
        if not args.reference:p.error("--board requires --reference")
        expected=json.loads(args.reference.read_text())["count"]
        with session(bitfile(),factored=True) as engine:
            start=perf_counter()
            run=engine.prepare(INT,W,H,masks=masks)
            opened=perf_counter()-start
            samples=[]
            for _ in range(31):
                start=perf_counter()
                count,cycles=run()
                samples.append(perf_counter()-start)
                if count!=expected:raise RuntimeError((expected,count))
            report=dict(count=count,spec=SPEC,prepare_s=opened,samples_s=samples,cycles=cycles,
                        programs=len(engine.loaded),median_us=median(samples)*1e6)
    else:
        try:schedule(INT,W,H,masks=masks)
        except FrontierCapacityError:pass
        else:raise RuntimeError("template should exceed one frontier bank")
        start=perf_counter()
        count=unrestricted(masks)
        reference_s=perf_counter()-start
        files=[p.name for p in write_factored_tree(INT,W,H,1,False,masks)]
        report=dict(rule=INT,width=W,height=H,spec=SPEC,count=count,reference_s=reference_s,files=files)
    args.output.write_text(json.dumps(report,indent=2)+"\n")
    print(count,report.get("median_us"),flush=True)

if __name__=="__main__":main()
