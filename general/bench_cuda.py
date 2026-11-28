"""Matched warm end-to-end multi-time queries on board ARM or desktop GPU."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
from general.cuda import CUDAScanner
from general.search import search_general


def test_queries():
    here=Path(__file__).resolve().parent
    specs={case:json.loads((here/(case+".json")).read_text())
           for case in ("multitime_glider","gosper_recovery")}
    centers=[(i*100,-75*i) for i in range(8)]
    specs["eight_local_observations"]=dict(
        free=[(x+a,y+b) for x,y in centers for a in (-1,0,1) for b in (-1,0,1)],
        checkpoints=[dict(time=1,live=centers)])
    return specs


def worker(args):
    scanner = CUDAScanner(args.cuda) if args.cuda else None
    specs=test_queries()
    print("READY",flush=True)
    for line in sys.stdin:
        mode,name=line.strip().split()
        result=search_general(specs[name],limit=0,count_only=mode=="count",scanner=scanner)
        if not result["exhaustive"]:
            raise RuntimeError(result["stop"])
        record={"hits":result["hits"],"factor_solves":result.get("factor_solves"),
                "tested":result.get("tested_assignments")}
        if mode=="verify":
            record["solutions"]=sorted(sorted(s["free_live"]) for s in result["solutions"])
        print(json.dumps(record),flush=True)


def benchmark(args):
    expected=json.loads(Path(__file__).with_name("benchmark_zynq.json").read_text())["cases"]
    proc=subprocess.Popen([sys.executable,"-m","general.bench_cuda","--worker"]+
                          (["--cuda",str(args.cuda.resolve())] if args.cuda else []),
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def ask(command):
        start=time.perf_counter_ns()
        proc.stdin.write(command); proc.stdin.flush()
        reply=proc.stdout.readline()
        elapsed=(time.perf_counter_ns()-start)*1e-9
        if not reply: raise RuntimeError("search worker exited")
        return elapsed,json.loads(reply)
    out=dict(measured_utc=datetime.now(timezone.utc).isoformat(),machine=platform.machine(),
             kernel=platform.release(),python=platform.python_version(),
             backend="CUDA" if args.cuda else "native CPU",
             scope="Send short query selector to persistent Python worker, parse constraints, "
                   "plan, allocate/copy query, count, receive result; excludes program startup. "
                   "Source JSON preloaded, no cached results/plans between requests.",
             warmup_ms=250,repeats=51,cases={})
    if args.cuda: out["dll_sha256"]=hashlib.sha256(args.cuda.read_bytes()).hexdigest()
    try:
        if proc.stdout.readline().strip()!=b"READY": raise RuntimeError("no READY handshake")
        for name in test_queries():
            if name in expected:
                _,verification=ask(("verify "+name+"\n").encode())
                if verification["solutions"]!=expected[name]["free_live"]:
                    raise RuntimeError("full witness lists differ from SAT/board")
                count=expected[name]["hits"]
            else:
                verification=None
                count=140**8
            request=("count "+name+"\n").encode()
            start=time.perf_counter()
            warmups=0
            while warmups==0 or time.perf_counter()-start<0.25:
                _,r=ask(request)
                if r["hits"]!=count: raise RuntimeError("wrong count during warmup")
                warmups+=1
            samples=[]
            for _ in range(51):
                elapsed,r=ask(request)
                if r["hits"]!=count: raise RuntimeError("wrong timed count")
                samples.append(elapsed)
            out["cases"][name]=dict(hits=count,verification=verification,warmups=warmups,
                                     wall_seconds=samples,median_seconds=statistics.median(samples),
                                     unique_factor_solves=r["factor_solves"],tested=r["tested"])
            print(name,out["cases"][name]["median_seconds"],flush=True)
    finally:
        proc.stdin.close()
        proc.wait(timeout=20)
        if proc.returncode: raise RuntimeError("benchmark worker failed")
    args.output.write_text(json.dumps(out,indent=2)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--worker",action="store_true")
    p.add_argument("--cuda",type=Path)
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    if args.worker: worker(args)
    elif args.output is None: p.error("parent requires --output")
    else: benchmark(args)
