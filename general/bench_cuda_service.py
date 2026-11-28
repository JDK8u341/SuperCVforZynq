"""Measure a sequence of different templates through the same GLQ1 binary protocol."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import statistics
import time
from general.bench_cuda import test_queries
from general.local_service import LocalCounterService


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--executable",type=Path)
    p.add_argument("--backend",required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    q=test_queries()["eight_local_observations"]
    order=[(47+73*i)%256 for i in range(256)]
    expected=[140**bin(mask).count("1")*372**(8-bin(mask).count("1")) for mask in order]
    rows=[];native=[]
    for profile in (False,True):
        start=time.perf_counter_ns()
        with LocalCounterService(q,args.executable,profile=profile) as service:
            initialization=(time.perf_counter_ns()-start)*1e-9
            warm=0
            start=time.perf_counter()
            while not warm or time.perf_counter()-start<0.25:
                i=warm%256
                if service.count(order[i])!=expected[i]: raise RuntimeError("incorrect warm-up")
                warm+=1
            if not profile:
                prep=initialization; wall_warm=warm
            for mask,check in zip(order,expected):
                t=time.perf_counter_ns()
                hits=service.count(mask)
                elapsed=(time.perf_counter_ns()-t)*1e-9
                if hits!=check: raise RuntimeError("incorrect count")
                if profile: native.append(service.native_seconds)
                else: rows.append(elapsed)
    report=dict(measured_utc=datetime.now(timezone.utc).isoformat(),backend=args.backend,
                kernel=platform.release(),machine=platform.machine(),python=platform.python_version(),
                scope="start count call, validate template, encode, write+flush 8 bytes, "
                      "native backend count, return complete arbitrary-precision integer via "
                      "same binary pipe, decode; includes GPU launch and readback on CUDA",
                preparation_seconds=prep,preparation="geometry and process start plus CUDA context "
                "when applicable, no evaluated seeds or query results",warmups=wall_warm,
                masks=order,hits=expected,wall_seconds=rows,median_seconds=statistics.median(rows),
                native_call_seconds=native,median_native_seconds=statistics.median(native),
                native_scope="separate profiled run in native worker, start with runtime mask already read; "
                             "stop after full multiword integer computed and available in C/C++ host memory. "
                             "Same closed-form arithmetic in both backends, GPU launch and readback included.")
    args.output.write_text(json.dumps(report,indent=2)+"\n")
    print("prep",prep,"pipe",statistics.median(rows),"native",statistics.median(native),flush=True)


if __name__=="__main__": main()
