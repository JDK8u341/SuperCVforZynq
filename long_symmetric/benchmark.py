"""Time complete transpose-orbit queries in a warm board session."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from statistics import median
import time

from life_search import Query
from long_symmetric.search import DEFAULT,session


def benchmark(bitfile=DEFAULT,repeats=9):
    result={"measured_utc":datetime.now(timezone.utc).isoformat(),
            "bitstream_sha256":hashlib.sha256(bitfile.read_bytes()).hexdigest(),
            "timing_scope":"Wall clock around warmed run including AXI start, completion, "
                           "per-lane counts and checksums; sampled replay measured separately.",
            "queries":[]}
    # Expected cycles, counts and checksums are independently reproduced by model.c.
    cases=[(8192,7,243,1004856,526892,1837518),
           (32768,0,14,84560,527875,704548),
           (1<<25,256,1599112,26155588885306,8921988,3260001)]
    with session(bitfile) as engine:
        result.update(lanes=engine.lanes,clock_mhz=engine.mhz)
        for count,horizon,hits,checksum,transpose_cycles,d4_cycles in cases:
            cycles=d4_cycles if engine.signature==0x44344f31 else transpose_cycles
            query=Query(count=count,transient=horizon,period=2,primitive=True,min_pop=3,max_pop=3)
            times=[]
            for _ in range(repeats+1):
                start=time.perf_counter()
                row=engine.run(query)
                times.append(time.perf_counter()-start)
                if (row["hits"],row["sum_ids"],row["active_cycles"])!=(hits,checksum,cycles):
                    raise RuntimeError(f"hardware mismatch on {count} seeds to {horizon}: {row}")
            sampled=engine.run(query,min(hits,5))["samples"]
            if len(sampled)!=min(hits,5) or any(a["seed"]>=b["seed"] for a,b in zip(sampled,sampled[1:])):
                raise RuntimeError("missing or unordered capture")
            if any(s["seed"]>=count for s in sampled):
                raise RuntimeError("captured seed outside prefix")
            result["queries"].append(dict(count=count,horizon=horizon,hits=hits,sum_ids=checksum,
                                          active_cycles=cycles,warmup_wall_seconds=times[0],
                                          wall_seconds=times[1:],median_wall_seconds=median(times[1:]),
                                          samples=sampled))
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bitfile",type=Path,default=DEFAULT)
    parser.add_argument("--repeats",type=int,default=9)
    args=parser.parse_args()
    if args.repeats<1:parser.error("repeats must be positive")
    print(json.dumps(benchmark(args.bitfile,args.repeats),indent=2))
