"""Compare runtime parameterized Life queries after structural preparation."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time

from general.bench_cuda import test_queries
from general.cuda import GPUBackend
from general.prepared import prepare_general
from general.search import search_general
from life_search import evolve


def requests(name):
    if name=="eight_local_observations":
        # Distinct template bits are supplied with each timed dispatch.
        return [(i*73+47)%256 for i in range(51)]
    if name=="gosper_recovery":
        return [(0,38+(i*5)%9,40+(i*5)%9) for i in range(51)]
    return [(1,2+(i*5)%7,4+(i*5)%7) for i in range(51)]


def reference(name,spec,params):
    if name=="eight_local_observations":
        return [140**bin(bits).count("1")*372**(8-bin(bits).count("1")) for bits in params]
    relaxed=deepcopy(spec)
    selected=sorted((c for c in relaxed["checkpoints"] if c["time"]),key=lambda c:c["time"])[params[0][0]]
    selected.pop("min_pop",None);selected.pop("max_pop",None)
    # Independently replay whole seeds returned by the unprepared search.
    populations=[]
    for sol in search_general(relaxed,limit=0)["solutions"]:
        state=set(map(tuple,sol["seed"]))
        for t in range(selected["time"]): state=evolve(state)
        populations.append(len(state))
    return [sum(lo<=n<=hi for n in populations) for _,lo,hi in params]


def worker(args):
    backend=GPUBackend(args.cuda) if args.cuda else None
    specs=test_queries()
    plans={}
    print("READY",flush=True)
    for line in sys.stdin:
        cmd,name,*values=line.strip().split()
        if cmd=="prepare":
            t=time.perf_counter_ns()
            plans[name]=prepare_general(specs[name],backend=backend)
            print(json.dumps({"seconds":(time.perf_counter_ns()-t)*1e-9}),flush=True)
            continue
        parameter=int(values[0]) if name=="eight_local_observations" else tuple(map(int,values))
        t=time.perf_counter_ns()
        hits=plans[name].count(parameter)
        print(json.dumps({"hits":hits,"seconds":(time.perf_counter_ns()-t)*1e-9}),flush=True)


def main(args):
    backend="CUDA" if args.cuda else "native CPU"
    report=dict(backend=backend,machine=platform.machine(),kernel=platform.release(),
                python=platform.python_version(),measured_utc=datetime.now(timezone.utc).isoformat(),
                scope="Cold structural preparation reported separately. Timed prefix/parameter "
                      "sent to persistent Python worker, executing fresh count. No candidate "
                      "simulation or query answers computed during preparation.",cases={})
    proc=subprocess.Popen([sys.executable,"-m","general.bench_cuda_prepared","--worker"]+
                          (["--cuda",str(args.cuda.resolve())] if args.cuda else []),
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def ask(cmd):
        t=time.perf_counter_ns()
        proc.stdin.write(cmd);proc.stdin.flush()
        reply=proc.stdout.readline()
        elapsed=(time.perf_counter_ns()-t)*1e-9
        if not reply: raise RuntimeError("worker exited")
        return elapsed,json.loads(reply)
    try:
        if proc.stdout.readline().strip()!=b"READY": raise RuntimeError("missing READY")
        for name,spec in test_queries().items():
            params=requests(name)
            expect=reference(name,spec,params)
            if len(set(expect))<2: raise ValueError("dynamic workload must vary outputs")
            cmds=[("count "+name+" "+(" ".join(map(str,p)) if isinstance(p,tuple) else str(p))+"\n").encode()
                  for p in params]
            prepare_wall,prep=ask(("prepare "+name+"\n").encode())
            warmups=0
            start=time.perf_counter()
            while warmups==0 or time.perf_counter()-start<0.25:
                i=warmups%len(cmds)
                _,r=ask(cmds[i])
                assert r["hits"]==expect[i], (name,params[i],r,expect[i])
                warmups+=1
            wall=[];inside=[]
            for i,cmd in enumerate(cmds):
                elapsed,r=ask(cmd)
                assert r["hits"]==expect[i]
                wall.append(elapsed);inside.append(r["seconds"])
            report["cases"][name]=dict(parameters=params,hits=expect,prepare_wall_seconds=prepare_wall,
                prepare_inside_seconds=prep["seconds"],warmups=warmups,wall_seconds=wall,
                query_seconds=inside,median_wall_seconds=statistics.median(wall),
                median_query_seconds=statistics.median(inside))
            print(name,statistics.median(wall),statistics.median(inside),flush=True)
    finally:
        proc.stdin.close()
        proc.wait(timeout=20)
        if proc.returncode: raise RuntimeError("worker failed")
    args.output.write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--worker",action="store_true");p.add_argument("--cuda",type=Path)
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    if args.worker: worker(args)
    elif args.output: main(args)
    else: p.error("--output required")

