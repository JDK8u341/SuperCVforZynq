"""Measure actual interactive plan.count(integer_mask) returning a complete Python int."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import statistics
import time
from general.bench_cuda import test_queries
from general.cuda import GPUBackend
from general.prepared import prepare_general


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cuda",type=Path);parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    query=test_queries()["eight_local_observations"]
    t=time.perf_counter_ns()
    backend=GPUBackend(args.cuda) if args.cuda else None
    plan=prepare_general(query,backend=backend)
    prep=(time.perf_counter_ns()-t)*1e-9
    if plan._notebook is None: raise RuntimeError("matched native Python extension missing")
    masks=[(i*73+47)%256 for i in range(256)]
    expected=[140**bin(m).count("1")*372**(8-bin(m).count("1")) for m in masks]
    start=time.perf_counter()
    warm=0
    while not warm or time.perf_counter()-start<0.25:
        i=warm%256
        assert plan.count(masks[i])==expected[i]
        warm+=1
    rows=[]
    for mask,correct in zip(masks,expected):
        start=time.perf_counter_ns()
        value=plan.count(mask)
        elapsed=(time.perf_counter_ns()-start)*1e-9
        if type(value) is not int or value!=correct: raise RuntimeError("wrong Python integer result")
        rows.append(elapsed)
    doc=dict(measured_utc=datetime.now(timezone.utc).isoformat(),python=platform.python_version(),
             machine=platform.machine(),kernel=platform.release(),backend="CUDA" if args.cuda else "CPU",
             scope="full in-process notebook plan.count(mask) call, dynamic Python integer input to "
                   "arbitrary-precision Python integer output; same native extension arithmetic source, "
                   "GPU includes kernel launch and readback; no solved outcomes retained",
             prepare_seconds=prep,warmups=warm,masks=masks,hits=expected,wall_seconds=rows,
             median_seconds=statistics.median(rows))
    args.output.write_text(json.dumps(doc,indent=2)+"\n")
    print("prep",prep,"median",statistics.median(rows),flush=True)


if __name__=="__main__": main()
