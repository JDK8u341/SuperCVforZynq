"""Validate disjoint light-cone scans on large boxes and against direct enumeration."""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np

from transfer.benchmark import INT
from transfer.benchmark_orbit_pipe import region,template
from transfer.frontier import rule_bytes
from transfer.orbit_pipe import BITFILE
from transfer.orbit_factors import session


def cases():
    corners=[(x,y) for x in (1,13,25,37) for y in (1,13)]
    sparse=[(x,y) for x in range(1,81,4) for y in range(1,41,4)]
    glider={(1,0),(2,1),(0,2),(1,2),(2,2)}
    interleaved=region(0,0,2,2)+region(6,2,2,2)
    return {
        "wide_int_repeated":template(INT,44,20,1,[pt for x,y in corners for pt in region(x,y,4,4)]),
        "wide_int_p2":template(INT,29,7,2,region(2,2,3,3)+region(20,2,3,3),s=True),
        "mixed_periods":template("B3/S23",18,8,2,region(1,1,3,3)+region(13,3,3,1)),
        "interleaved_rows":template("B/S012345678",8,4,1,interleaved),
        "isolated_200":template("B/S012345678",81,41,1,sparse),
        "mandatory_still":template("B3/S23",19,6,1,region(1,0,3,3),region(13,2,2,2)),
        "forced_gliders":template("B3/S23",24,8,4,[],[(x+a,y+2) for a in (0,19) for x,y in glider],d=(1,1)),
        "c6_scattered":template(INT,36,7,6,[(0,0),(35,6)],d=(0,1)),
        "empty_only":template("B3/S23",16,5,1,[]),
    }


def direct(q):
    """Independent exhaustive evolution in the entire rectangle (up to 16 free bits)."""
    init=q["initial"];h,w=len(init),len(init[0]);free=[];on=[]
    for y,row in enumerate(init):
        for x,c in enumerate(row):
            if c=="?":free.append((x,y))
            elif c=="#":on.append((x,y))
    table=np.frombuffer(rule_bytes(q["rule"]),np.uint8)
    count=0;best=None;p=q["period"];dx,dy=q["displacement"]
    for begin in range(0,1<<len(free),256):
        ids=np.arange(begin,min(begin+256,1<<len(free)))
        start=np.zeros((len(ids),h+2,w+2),np.uint8)
        for x,y in on:start[:,y+1,x+1]=1
        for k,(x,y) in enumerate(free):start[:,y+1,x+1]=(ids>>k)&1
        state=start;common=start.copy();ok=start.any((1,2))
        target=np.roll(start,(dy,dx),axis=(1,2))
        for t in range(1,p+1):
            pad=np.pad(state,((0,0),(1,1),(1,1)));key=np.zeros(start.shape,np.uint16)
            for y in range(3):
                for x in range(3):key|=pad[:,y:y+h+2,x:x+w+2].astype(np.uint16)<<(3*y+x)
            state=table[key];common&=state
            ok&=~(state[:,0,:].any(1)|state[:,-1,:].any(1)|state[:,:,0].any(1)|state[:,:,-1].any(1))
            if t==p:ok&=(state==target).all((1,2))
            elif dx==dy==0:ok&=~(state==start).all((1,2))
        if q["statorless"]:ok&=~common.any((1,2))
        count+=int(ok.sum())
        if best is None and ok.any():
            mask=int(ids[np.argmax(ok)])
            best=sum(1<<(y*w+x) for x,y in on)+sum(1<<(y*w+x) for i,(x,y) in enumerate(free) if mask>>i&1)
    return count,best


def expected(name,q):
    if name=="isolated_200":return (1<<200)-1,1<<(81+1)
    if name=="wide_int_repeated":
        # Independent direct enumeration of one 4x4 component, including its
        # halo, and the Cartesian product of eight labeled positions.
        local=template(INT,4,4,1,region(0,0,4,4))
        n,small=direct(local)
        minimum=sum(1<<(44*(1+y)+1+x) for y in range(4) for x in range(4) if small>>(4*y+x)&1)
        return (n+1)**8-1,minimum
    return direct(q)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path);ap.add_argument("--library",type=Path)
    ap.add_argument("--bitfile",type=Path,default=BITFILE);ap.add_argument("--workers",type=int,default=1)
    ap.add_argument("--repeats",type=int,default=11);ap.add_argument("--reverse",action="store_true")
    ap.add_argument("--reference",type=Path);ap.add_argument("--generate",action="store_true")
    a=ap.parse_args();qs=cases()
    if a.generate:
        a.output.write_text(json.dumps({k:dict(query=q,expected=expected(k,q)) for k,q in qs.items()},indent=2)+"\n")
        return
    if not a.reference or a.repeats<1:ap.error("reference and positive repeats required")
    ref=json.loads(a.reference.read_text());report={}
    with session(bitfile=a.bitfile,library=a.library,workers=a.workers) as prepare:
        for k in (reversed(qs) if a.reverse else qs):
            q=qs[k];assert ref[k]["query"]==q
            start=perf_counter();run=prepare(q);setup=perf_counter()-start
            times=[]
            for _ in range(a.repeats+1):
                start=perf_counter();v=run();times.append((perf_counter()-start)*1e6)
                if [v["count"],v["minimum"]]!=ref[k]["expected"]:raise RuntimeError((k,v,ref[k]["expected"]))
            report[k]=dict(result=v,prepare_s=setup,first_us=times[0],samples_us=times[1:],median_us=median(times[1:]))
            print(k,v["count"],round(median(times[1:]),2),flush=True)
            a.output.write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":main()
