"""Time complete native oscillator queries, optionally against the prior binary."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from statistics import median
import subprocess
import time

from check import step
from query import arguments


def run(binary, opts, filter_stator):
    start = time.monotonic()
    output = subprocess.check_output([str(binary), *opts], text=True)
    # Read the old searcher's candidate rows and apply the required stator
    # filter; preserve its native CPU time separately from the outer latency.
    records = [json.loads(line) for line in output.splitlines()]
    end_process = time.monotonic()
    summary = records[-1]
    assert summary["exhaustive"]
    if filter_stator:
        result = 0
        for row in records[:-1]:
            live = {(x,y) for y,r in enumerate(row["rows"]) for x in range(row["width"]) if (r>>x)&1}
            if not (live & step(live)):
                result += 1
    else:
        result = summary["solutions"]
    return dict(hits=result, native_matches=summary["solutions"], wall_seconds=time.monotonic()-start,
                process_and_parse_seconds=end_process-start, process_cpu_seconds=summary["cpu_seconds"],
                row_candidates=summary["row_candidates"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=Path(__file__).with_name("life-exact"))
    p.add_argument("--prior", type=Path)
    p.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[1])
    args = p.parse_args()
    e = args.project / "examples"
    charts = [("all_p2_tall", {"width":5,"height":10,"period":2,"count_only":True},39580,True),
              ("statorless_6x6",{"width":6,"height":6,"period":2,"statorless":True},0,True)]
    for name,hits in (("phoenix",2),("mazing",1),("pentadecathlon",1)):
        charts.append((name,json.loads((e/("statorless_"+name+".json")).read_text()),hits,False))
    result = {"measured_utc":datetime.now(timezone.utc).isoformat(),
              "sha256":hashlib.sha256(args.binary.read_bytes()).hexdigest(),"queries":{}}
    if args.prior:
        result["prior_sha256"] = hashlib.sha256(args.prior.read_bytes()).hexdigest()
    for name,spec,hits,compare in charts:
        case = {"spec":spec}
        for label,binary in (("prior",args.prior),("optimized",args.binary)):
            if label == "prior" and (not compare or binary is None):
                continue
            postfilter = label == "prior" and spec.get("statorless",False)
            opts = arguments(spec)
            if postfilter:
                opts.remove("--statorless")
            trials = [run(binary,opts,postfilter) for _ in range(4)]
            assert all(row["hits"]==hits for row in trials)
            case[label] = {"warmup":trials[0], "runs":trials[1:],
                           "median_wall_seconds":median(r["wall_seconds"] for r in trials[1:])}
        result["queries"][name] = case
    print(json.dumps(result,indent=2))


if __name__ == "__main__":
    main()
