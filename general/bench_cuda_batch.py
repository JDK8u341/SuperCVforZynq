"""In-process streaming of varying local templates to prepared CPU/CUDA layouts."""
import argparse
import ctypes as C
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import statistics
import struct
import time
from general.bench_cuda import test_queries
from general.cuda import GPUBackend
from general.prepared import prepare_general


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--cuda",type=Path)
    args=p.parse_args()
    query=test_queries()["eight_local_observations"]
    start=time.perf_counter_ns()
    backend=GPUBackend(args.cuda) if args.cuda else None
    plan=prepare_general(query,backend=backend)
    prepare=(time.perf_counter_ns()-start)*1e-9
    report=dict(measured_utc=datetime.now(timezone.utc).isoformat(),machine=platform.machine(),
                kernel=platform.release(),python=platform.python_version(),
                backend="CUDA" if args.cuda else "CPU",plan_seconds=prepare,
                scope="in-process public batch API, copy new binary masks into writable input, "
                "run count, copy full multiword binary result out. CUDA upload/launch/readback "
                "included. Test oracle and input generation outside timer. No persistent result cache.",
                mask_rule="mask[j]=(start*73+j*37+47)%256, start=0..255",cases={})
    for size in (1,8,256):
        t=time.perf_counter_ns(); batch=plan.batch(size); setup=(time.perf_counter_ns()-t)*1e-9
        inputs=[];expected=[]
        for i in range(256):
            params=[(i*73+j*37+47)%256 for j in range(size)]
            inputs.append(struct.pack("<"+"Q"*size,*params))
            check=[140**bin(k).count("1")*372**(8-bin(k).count("1")) for k in params]
            expected.append(b"".join(n.to_bytes(batch.words*4,"little") for n in check))
        dest=C.addressof(batch.templates); nbytes=8*size
        def run(i):
            start=time.perf_counter_ns()
            C.memmove(dest,inputs[i],nbytes)
            batch.run()
            actual=bytes(batch.counts)
            elapsed=(time.perf_counter_ns()-start)*1e-9
            if actual!=expected[i]: raise RuntimeError("incorrect multiword result")
            return elapsed
        warmups=0
        start=time.perf_counter()
        while not warmups or time.perf_counter()-start<0.25:
            run(warmups%256);warmups+=1
        timings=[run(i) for i in range(256)]
        report["cases"][str(size)]=dict(prep_batch_seconds=setup,warmups=warmups,
                wall_seconds=timings,median_seconds=statistics.median(timings),
                compared_integer_counts=256*size)
        print(size,statistics.median(timings),flush=True)
    args.output.write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__": main()
