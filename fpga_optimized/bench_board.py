"""Measure the warm public Python path and validate the FPGA's full witnesses."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import statistics
import time

from life_search import MOD, Query, witness
from fpga_optimized.search import DEFAULT, session


def flip_id(seed,height,dx,dy):
    return sum(1<<((4-x if dx<0 else x)+5*(height-1-y if dy<0 else y))
               for x in range(5) for y in range(height) if (seed>>(x+y*5))&1)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("prior",type=Path,help="independent FPGA/LLS benchmark board.json")
    ap.add_argument("out",type=Path)
    ap.add_argument("--reload",action="store_true",help="force installation of a newly built bitfile")
    ap.add_argument("--bitfile",type=Path,default=DEFAULT,help="test a staged overlay before installation")
    args=ap.parse_args()
    source=json.loads(args.prior.read_text())["queries"]
    record={"measured_utc":datetime.now(timezone.utc).isoformat(),"checks":[],"queries":[]}
    start=time.perf_counter_ns()
    with session(args.bitfile,force_download=args.reload) as engine:
        record["entry_seconds"]=(time.perf_counter_ns()-start)*1e-9
        record["forced_download"]=args.reload
        for h in (4,5):
            name="recurrence" if h==4 else "five_cell_gliders"
            ids=source[name]["export"]["ids"]
            for dx,dy in ((1,1),(1,-1),(-1,1),(-1,-1)):
                for pop in (0,1,2,3,4,5):
                    q=Query(count=1<<(5*h),period=4,dx=dx,dy=dy,
                            min_pop=pop or 1,max_pop=pop or 256)
                    r=engine.run(q,100)
                    expected=sorted(flip_id(v,h,dx,dy) for v in ids if not pop or pop==5)
                    assert [s["seed"] for s in r["samples"]]==expected
                    assert (r["hits"],r["sum_ids"])==(len(expected),sum(expected))
                    record["checks"].append(dict(height=h,pop=pop,dx=dx,dy=dy,
                        hits=r["hits"],sum_ids=r["sum_ids"],representatives=r["representatives"]))
        fixed=tuple((5+i%5,5+i//5) for i in range(25) if 2245 & (1<<i))
        filtered=[Query(period=4,dx=1,dy=1,fixed=fixed,seed_mask=0),
                  Query(period=4,dx=1,dy=1,seed_mask=0,min_pop=0),
                  Query(period=4,dx=1,dy=1,first=2145,count=200),
                  Query(period=4,dx=1,dy=1,first=2145,count=100,stride=2),
                  Query(period=4,dx=1,dy=1,first=MOD-64,count=128,seed_mask=3,fixed=fixed),
                  Query(period=4,dx=-1,dy=-1,live=((0,0),),count=128)]
        record["filtered_checks"]=[]
        for q in filtered:
            r=engine.run(q,4)
            aggregate=engine.run(q)
            if q.count==MOD:
                wanted=(MOD,MOD*(MOD-1)//2,list(range(4)))
            else:
                ids=[(q.first+i*q.stride)%MOD for i in range(q.count)]
                ids=[seed for seed in ids if witness(q,seed) is not None]
                wanted=len(ids),sum(ids),ids[:4]
            if (r["hits"],r["sum_ids"],[s["seed"] for s in r["samples"]])!=wanted:
                raise RuntimeError(f"feature/alias result differs for {q}")
            if (aggregate["hits"],aggregate["sum_ids"])!=wanted[:2]:
                raise RuntimeError(f"native aggregate differs for {q}")
            record["filtered_checks"].append(dict(hits=r["hits"],sum_ids=r["sum_ids"],
                                                   samples=[s["seed"] for s in r["samples"]]))
        for name,q in [("recurrence",Query(count=1<<20,period=4,dx=1,dy=1)),
                        ("five_cell_gliders",Query(period=4,dx=1,dy=1,min_pop=5,max_pop=5))]:
            expected=source[name]["export"]
            def run():
                start=time.perf_counter_ns()
                r=engine.run(q)
                elapsed=(time.perf_counter_ns()-start)*1e-9
                if (r["hits"],r["sum_ids"])!=(expected["hits"],expected["sum_ids"]):
                    raise RuntimeError("unmatched FPGA result")
                return elapsed,r
            deadline=time.monotonic()+.25
            warm=0
            while time.monotonic()<deadline:
                run()
                warm+=1
            rows=[run() for _ in range(51)]
            wall=[s for s,_ in rows]
            info={k:v for k,v in rows[-1][1].items() if k not in ("batch_seconds","candidates_per_second")}
            record["queries"].append(dict(name=name,wall_seconds=wall,
                median_wall_seconds=statistics.median(wall),warmup_rounds=warm,**info))
    args.out.write_text(json.dumps(record,indent=2)+"\n")


if __name__=="__main__":
    main()
