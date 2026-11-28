"""Measure the desktop multicore orbit models with a complete count and checksum."""
import argparse
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import time


def measure(path):
    timings=[]
    env=dict(os.environ,OMP_NUM_THREADS="12")
    for _ in range(4):
        start=time.perf_counter()
        r=json.loads(subprocess.check_output([str(path),"33554432","256"],env=env))
        timings.append(time.perf_counter()-start)
        if (r["hits"],r["sum_ids"])!=(1599112,26155588885306): raise RuntimeError(r)
    return dict(warmup_s=timings[0],wall_seconds=timings[1:],median_seconds=median(timings[1:]),result=r)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("transpose","d4","output"):p.add_argument(k,type=Path)
    a=p.parse_args()
    results={k:measure(getattr(a,k)) for k in ("transpose","d4")}
    a.output.write_text(json.dumps(results,indent=2)+"\n")
