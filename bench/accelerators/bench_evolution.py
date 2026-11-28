"""Third-party simulation of all seeds of the pinned oscillator and multi-time cases."""
import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import time
from bench_exact_matched import ROOT


def workload(name):
    fixed=[];free=[];checks=[];period=0
    if name in ("mazing","pentadecathlon"):
        spec=json.loads((ROOT/"examples"/("statorless_"+name+".json")).read_text())
        pattern=spec["initial"];width=len(pattern[0]);height=len(pattern)
        for y,row in enumerate(pattern):
            for x,v in enumerate(row):
                if v=="#": fixed.append((x,y))
                if v=="?": free.append((x,y))
        period=t=spec["period"]
        # Reject the first out-of-box birth, so a one-cell halo suffices.
        x0=y0=1;w=width+2;h=height+2
        box=[1,1,1,width+1,height+1]
    else:
        spec=json.loads((ROOT/"general"/(name+".json")).read_text())
        fixed=spec.get("fixed",[]);free=spec["free"]
        t=max([v["time"] for v in spec["checkpoints"]]+[v["from"] for v in spec.get("translations",[])])
        cells=fixed+free
        x0=t-min(x for x,y in cells);y0=t-min(y for x,y in cells)
        w=max(x for x,y in cells)+x0+t+1;h=max(y for x,y in cells)+y0+t+1
        box=[0,0,0,0,0]
        for c in spec["checkpoints"]:
            checks.append((c["time"],c.get("min_pop",0),c.get("max_pop",w*h),0,0,0,c.get("live",[]),c.get("dead",[])))
        for c in spec.get("translations",[]):
            assert c["to"]==0
            checks.append((c["from"],0,w*h,-c["dx"],-c["dy"],1,[],[]))
    def coords(a):return [len(a),*((y+y0)*w+x+x0 for x,y in a)]
    cmd=[w,h,t,period,*box,*coords(fixed),*coords(free),len(checks)]
    for at,lo,hi,dx,dy,shift,on,off in checks:
        cmd.extend([at,lo,hi,dx,dy,shift,*coords(on),*coords(off)])
    return (" ".join(map(str,cmd))+"\n").encode(),free, fixed


def run(binary,engine,output,folder):
    data={}
    with subprocess.Popen([str(binary),engine],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        if proc.stdout.readline().strip()!=b"READY":raise RuntimeError("startup")
        for name in ("multitime_glider","gosper_recovery","mazing","pentadecathlon"):
            command,free,pinned=workload(name)
            if name in ("mazing","pentadecathlon"):
                rows=json.loads((folder/"exact_cuda.json").read_text())["cases"][name]["rows"]
                expected=sorted(sum(1<<j for j,(x,y) in enumerate(free) if r[y]&(1<<x)) for r in rows)
            else:
                sols=json.loads((folder/"bench_cuda_rtx.json").read_text())["cases"][name]["verification"]["solutions"]
                expected=sorted(sum(1<<j for j,p in enumerate(free) if p in s) for s in sols)
            samples=[]
            for i in range(4):
                t=time.perf_counter();proc.stdin.write(command);proc.stdin.flush()
                line=proc.stdout.readline();elapsed=time.perf_counter()-t
                result=list(map(int,line.split()))
                if result!=[len(expected),*expected]:raise RuntimeError((engine,name,result,expected))
                samples.append(elapsed)
            data[name]=dict(warmup_seconds=samples[0],wall_seconds=samples[1:],median_seconds=median(samples[1:]),
                            hits=len(expected),ids=expected,free=free,assignments=1<<len(free))
            print(engine,name,median(samples[1:]),flush=True)
        proc.stdin.close()
        if proc.wait(): raise RuntimeError("engine failed")
    output.write_text(json.dumps(data,indent=2)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("binary",type=Path);p.add_argument("engine");p.add_argument("output",type=Path)
    a=p.parse_args();run(a.binary,a.engine,a.output,a.output.parent)
