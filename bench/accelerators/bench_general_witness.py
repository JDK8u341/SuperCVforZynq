"""Measure full general-search witnesses, including native worker reply serialization."""
import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    parser.add_argument("--cuda",type=Path)
    a=parser.parse_args()
    root=Path(__file__).resolve().parents[2]
    reference=json.loads((root/"general"/"benchmark_zynq.json").read_text())["cases"]
    args=[sys.executable,"-m","general.bench_cuda","--worker"]
    if a.cuda: args+=["--cuda",str(a.cuda.resolve())]
    records={}
    with subprocess.Popen(args,cwd=root,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        if proc.stdout.readline().strip()!=b"READY": raise RuntimeError("worker startup")
        for case in ("multitime_glider","gosper_recovery"):
            request=("verify "+case+"\n").encode()
            def run():
                start=time.perf_counter_ns()
                proc.stdin.write(request);proc.stdin.flush()
                reply=proc.stdout.readline()
                elapsed=(time.perf_counter_ns()-start)*1e-9
                r=json.loads(reply)
                if r["solutions"]!=reference[case]["free_live"]:raise ValueError(case)
                return elapsed
            start=time.monotonic()
            while time.monotonic()-start<0.25:run()
            timings=[run() for _ in range(15)]
            records[case]=dict(wall_seconds=timings,median_seconds=median(timings),
                               solutions=reference[case]["free_live"])
        proc.stdin.close()
        if proc.wait():raise RuntimeError("worker failed")
    a.output.write_text(json.dumps(records,indent=2)+"\n")
