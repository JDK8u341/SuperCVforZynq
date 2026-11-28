"""Matched CPU/CUDA full queries. Verify witnesses by independent unbounded simulation."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "exact"))
from check import step
from query import arguments


def cases():
    yield "still8", dict(width=8, height=8, period=1, count_only=True), 4782724
    yield "all_p2_tall", dict(width=5, height=10, period=2, count_only=True), 39580
    yield "statorless_6x6", dict(width=6, height=6, period=2, statorless=True), 0
    for name, n in (("phoenix", 2), ("mazing", 1), ("pentadecathlon", 1)):
        yield name, json.loads((ROOT / "examples" / ("statorless_"+name+".json")).read_text()), n


def decode(q):
    pattern=q.get("initial", [])
    w=len(pattern[0]) if pattern else q["width"]
    h=len(pattern) if pattern else q["height"]
    pins=[sum((v=="#")<<x for x,v in enumerate(row)) for row in pattern]
    free=[y*w+x for y,row in enumerate(pattern) for x,v in enumerate(row) if v=="?"]
    mode=len(free) if pattern else (-2 if q.get("count_only") else -1)
    payload=[w,h,q["period"],int(q.get("statorless",False)),mode,*pins,*free]
    def rows(v):
        if not pattern: return [(v>>(y*w))&((1<<w)-1) for y in range(h)]
        answer=pins.copy()
        for k,pos in enumerate(free):
            if v&(1<<k): answer[pos//w]|=1<<(pos%w)
        return answer
    return (" ".join(map(str,payload))+"\n").encode(),rows


def one(binary, label, repeats, oracle=None):
    start=time.perf_counter()
    proc=subprocess.Popen([str(binary.resolve())],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    if proc.stdout.readline().strip()!=b"READY": raise RuntimeError("worker startup failed")
    result=dict(startup_s=time.perf_counter()-start,cases={})
    try:
        for name,q,expected in cases():
            command,rows=decode(q)
            measured=[]
            witness_rows=None
            for rnd in range(repeats+1):
                start=time.perf_counter_ns()
                proc.stdin.write(command); proc.stdin.flush()
                reply=proc.stdout.readline()
                elapsed=(time.perf_counter_ns()-start)*1e-9
                if not reply: raise RuntimeError("engine stopped on "+name)
                values=reply.split()
                if values[0]==b"COUNT":
                    if not q.get("count_only") or int(values[1])!=expected: raise ValueError(reply)
                else:
                    ids=list(map(int,values[2:]))
                    if int(values[0])!=expected or len(ids)!=expected or len(set(ids))!=expected:
                        raise ValueError((name,reply))
                    actual=sorted(rows(v) for v in ids)
                    if witness_rows is not None and actual!=witness_rows: raise ValueError("inconsistent")
                    witness_rows=actual
                if rnd: measured.append(elapsed)
                else: warm=elapsed
            if witness_rows is not None:
                for row in witness_rows:
                    live={(x,y) for y,r in enumerate(row) for x in range(r.bit_length()) if r&(1<<x)}
                    common=live.copy(); cur=live
                    for t in range(1,q["period"]+1):
                        cur=step(cur); common&=cur
                        if (cur==live)!=(t==q["period"]): raise ValueError("wrong least period")
                        w=len(q["initial"][0]) if "initial" in q else q["width"]
                        if any(not(0<=x<w and 0<=y<len(row)) for x,y in cur): raise ValueError("escaped box")
                    if common: raise ValueError("permanent live cell")
            result["cases"][name]=dict(hits=expected,rows=witness_rows,wall_seconds=measured,
                                        median_seconds=median(measured),warmup_seconds=warm)
            if oracle:
                record=result["cases"][name]
                timings=[]
                for _ in range(4):
                    t=time.perf_counter_ns()
                    answer=subprocess.check_output([str(oracle.resolve()),*arguments(q)])
                    records=list(map(json.loads,answer.splitlines()))
                    timings.append((time.perf_counter_ns()-t)*1e-9)
                    if records[-1]["solutions"]!=expected or not records[-1]["exhaustive"]: raise ValueError(name)
                    if witness_rows is not None and sorted(r["rows"] for r in records[:-1])!=witness_rows:
                        raise ValueError("native solver disagrees")
                record.update(production_cli_s=timings[1:],production_cli_median_s=median(timings[1:]))
            print(label,name,result["cases"][name]["median_seconds"],flush=True)
    finally:
        proc.stdin.close()
        if proc.wait()!=0: raise RuntimeError("worker failed")
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--label",required=True);p.add_argument("--oracle",type=Path)
    p.add_argument("--repeats",type=int,default=7)
    args=p.parse_args()
    report=one(args.binary,args.label,args.repeats,args.oracle)
    report.update(label=args.label,time_utc=datetime.now(timezone.utc).isoformat(),platform=platform.platform(),
                  binary_sha256=hashlib.sha256(args.binary.read_bytes()).hexdigest(),
                  scope="Persistent process, request through newline-delimited full reply, startup separate.")
    args.output.write_text(json.dumps(report,indent=2)+"\n")
