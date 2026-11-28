"""Run on the board with its PYNQ Python. Fresh searches are measured inside one locked session."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from life_search import MOD, Query, witness


def capture_case(core, q, expected, repeats, warm_seconds):
    start = time.perf_counter()
    warmups = 0
    while not warmups or time.perf_counter()-start < warm_seconds:
        r = core.run(q)
        if (r["hits"],r["sum_ids"]) != expected:
            raise AssertionError(r)
        warmups += 1
    times = []
    for _ in range(repeats):
        before = time.perf_counter_ns()
        r = core.run(q)
        times.append((time.perf_counter_ns()-before)*1e-9)
        if (r["processed"],r["hits"],r["sum_ids"]) != (q.count,*expected):
            raise AssertionError(r)
    target = core.run(q, sample_limit=3)
    if any(witness(q,s["seed"]) is None for s in target["samples"]):
        raise AssertionError("independent sparse replay failed")
    return dict(raw_wall_seconds=times, median_wall_seconds=statistics.median(times),
                warmups=warmups, counters=r, sample_ids=[s["seed"] for s in target["samples"]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay",choices=("diagonal","long"))
    parser.add_argument("out",type=Path)
    parser.add_argument("--bitfile",type=Path)
    args = parser.parse_args()
    if args.overlay=="diagonal":
        from fpga_optimized.search import DEFAULT, session
        queries=[("dense",Query(count=1<<20,period=4,dx=1,dy=1),(24,4415796)),
                 ("five",Query(period=4,dx=1,dy=1,min_pop=5,max_pop=5),(36,141439284))]
    else:
        from long_search.search import DEFAULT, session
        queries=[("precursors", Query(transient=256,period=2,primitive=True,min_pop=3,max_pop=3),
                  (1599112,26155588885306))]
    bitfile = args.bitfile or DEFAULT
    result = dict(measured_utc=datetime.now(timezone.utc).isoformat(),
                  bitstream_sha256=hashlib.sha256(bitfile.read_bytes()).hexdigest(), queries={})
    before = time.perf_counter()
    with session(bitfile) as dev:
        result["session_open_seconds"]=time.perf_counter()-before
        if args.overlay=="long":
            for n,t in [(7,0),(53,1),(512,8),(1024,256)]:
                q=Query(count=n,transient=t,period=2,primitive=True,min_pop=3,max_pop=3)
                ids=[i for i in range(n) if witness(q,i) is not None]
                check=dev.run(q,n)
                if ([i["seed"] for i in check["samples"]],check["hits"],check["sum_ids"]) != (ids,len(ids),sum(ids)):
                    raise AssertionError("FPGA disagrees with sparse oracle for horizon {}".format(t))
        for name,q,signature in queries:
            row = capture_case(dev,q,signature,7 if args.overlay=="long" else 51,0.25)
            result["queries"][name]=row
            print(name, row["median_wall_seconds"], row["counters"],flush=True)
    args.out.write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    main()
