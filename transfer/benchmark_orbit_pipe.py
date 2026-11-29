"""Compare exact counts and minimum seeds across independent PL, CPU and CUDA scans."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np

from transfer.benchmark import INT
from transfer.frontier import rule_bytes
from transfer.orbit_pipe import BITFILE,encode,session
from transfer.benchmark_index import lookup_clock
from contextlib import ExitStack


def template(rule,w,h,p,free,on=(),d=(0,0),s=False):
    free=set(free);on=set(on)
    assert not free&on
    return dict(rule=rule,period=p,displacement=list(d),statorless=s,
                initial=["".join("?" if (x,y) in free else "#" if (x,y) in on else "."
                                 for x in range(w)) for y in range(h)])


def region(x,y,w,h):
    return [(a,b) for b in range(y,y+h) for a in range(x,x+w)]


def cases():
    glider={(2,1),(3,2),(1,3),(2,3),(3,3)}
    ship={(1,2),(4,2),(5,3),(1,4),(5,4),(2,5),(3,5),(4,5),(5,5)}
    block=region(6,6,2,2)
    return {
        "int_still8":template(INT,8,8,1,region(1,1,4,4),block),
        "int_p2_statorless8":template(INT,8,8,2,region(1,2,5,3),s=True),
        "life_p4_glider8":template("B3/S23",8,8,4,region(1,1,4,4),d=(1,1)),
        "life_p4_glider_west":template("B3/S23",8,7,4,region(2,1,4,4),d=(-1,1)),
        "int_orthogonal_c6":template(INT,8,8,6,region(1,1,5,3),d=(0,-1)),
        "life_orthogonal_c6":template("B3/S23",8,8,6,region(1,2,5,3),d=(0,1)),
        "known_orthogonal_c6":template("B2cin3aijy6c/S02-in3i",8,8,6,region(1,2,5,3),d=(1,0)),
        "p3_statorless8":template("B2e3e4c/S0",8,8,3,region(2,2,4,3),s=True),
        "p4_statorless8":template("B345/S25",8,8,4,region(1,2,4,3),s=True),
        "fully_pinned_glider":template("B3/S23",8,8,4,[],glider,d=(1,1)),
        "opposite_shift":template("B3/S23",8,8,4,[],glider,d=(-1,-1)),
        "lwss_half_period":template("B3/S23",8,8,2,[],ship,d=(1,0)),
        "forbidden_halo":template("B1/S",8,8,1,[],[(7,7)]),
        "p5_sparse":template("B/S012345678",7,3,5,[(0,0),(6,2)]),
        "full_u64_min":template("B/S012345678",8,8,1,[],region(0,0,8,8)),
        "scatter_dense":template("B/S012345678",8,8,1,[(i*5%8,i//8*3+i%3) for i in range(16)],[(7,7)]),
    }


def oracle(q, *, witnesses=False):
    """Evolve candidate batches with spatial shifts and a dead halo, using NumPy."""
    rule,mode,on,off,n=encode(q)
    w,h,p=mode&15,(mode>>4)&15,(mode>>8)&7
    dx,dy=q["displacement"]
    unknown=[8*y+x for y in range(h) for x in range(w) if not (on|off)>>(8*y+x)&1]
    table=np.frombuffer(rule_bytes(rule),np.uint8)
    total=0;first=None
    seeds=[] if witnesses else None
    for begin in range(0,n,512):
        ids=np.arange(begin,min(begin+512,n),dtype=np.uint64)
        codes=np.full(len(ids),on,dtype=np.uint64)
        for i,k in enumerate(unknown):codes|=((ids>>i)&1)<<k
        initial=np.zeros((len(ids),h+2,w+2),np.uint8)
        for y in range(h):
            for x in range(w):initial[:,y+1,x+1]=(codes>>(8*y+x))&1
        target=np.roll(initial,(dy,dx),axis=(1,2))
        state=initial;common=initial.copy()
        eligible=codes!=0
        for t in range(1,p+1):
            pad=np.pad(state,((0,0),(1,1),(1,1)))
            indices=np.zeros(initial.shape,np.uint16)
            for y in range(3):
                for x in range(3):indices|=pad[:,y:y+h+2,x:x+w+2].astype(np.uint16)<<(3*y+x)
            state=table[indices]
            eligible&=~(state[:,0,:].any(1)|state[:,-1,:].any(1)|state[:,:,0].any(1)|state[:,:,-1].any(1))
            if t==p:eligible&=(state==target).all(axis=(1,2))
            elif dx==dy==0:eligible&=~(state==initial).all(axis=(1,2))
            common&=state
        if q["statorless"]:eligible&=~common.any(axis=(1,2))
        hits=codes[eligible];total+=len(hits)
        if len(hits) and first is None:first=int(hits[0])
        if witnesses:seeds.extend(map(int,hits))
    if witnesses:return seeds
    return dict(count=total,minimum=first,candidates=n,exhaustive=True)

def summarize(folder):
    result={}
    for kind in ("pipe","factors"):
        prefix="orbit_"+kind+"_"
        references=json.loads((folder/(prefix+"oracle.json")).read_text())
        section={}
        for k,ref in references.items():
            expected=ref["expected"] if kind=="factors" else [ref["answer"]["count"],ref["answer"]["minimum"]]
            section[k]=dict(count=expected[0],minimum=expected[1],backends={})
        for backend in ("board","cuda","ryzen1","ryzen8"):
            files=[prefix+backend+"_r"+str(i)+".json" for i in (1,2,3)]
            runs=[json.loads((folder/name).read_text()) for name in files]
            if any(set(r)!=set(references) for r in runs):raise ValueError("inconsistent case sets")
            for k,v in section.items():
                for r in runs:
                    answer=r[k]["answer" if kind=="pipe" else "result"]
                    if not answer["exhaustive"] or (answer["count"],answer["minimum"])!=(v["count"],v["minimum"]):
                        raise ValueError((kind,k,backend,"output mismatch"))
                    if kind=="pipe" and r[k]["sha256"]!=references[k]["sha256"]:raise ValueError("template mismatch")
                timings=[r[k]["median_us"] for r in runs]
                v["backends"][backend]=dict(median_us=median(timings),process_medians_us=timings,source_files=files)
        result[kind]=section
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    ap.add_argument("--library",type=Path)
    ap.add_argument("--bitfile",type=Path,default=BITFILE)
    ap.add_argument("--workers",type=int,default=1)
    ap.add_argument("--reference",type=Path)
    ap.add_argument("--generate",action="store_true")
    ap.add_argument("--summarize",type=Path,help="Directory containing both oracle files and three process runs per backend")
    ap.add_argument("--reverse",action="store_true")
    ap.add_argument("--repeats",type=int,default=11)
    ap.add_argument("--divider",type=int,help="Use a timing-qualified slower FCLK divider during the PL run")
    args=ap.parse_args()
    if args.summarize:
        args.output.write_text(json.dumps(summarize(args.summarize),indent=2)+"\n")
        return
    if args.repeats<1:ap.error("repeats must be positive")
    queries=cases()
    signatures={name:hashlib.sha256(json.dumps(q,sort_keys=True).encode()).hexdigest() for name,q in queries.items()}
    if args.generate:
        result={k:dict(query=q,sha256=signatures[k],answer=oracle(q)) for k,q in queries.items()}
        args.output.write_text(json.dumps(result,indent=2)+"\n")
        print({k:r["answer"]["count"] for k,r in result.items()})
        return
    if not args.reference:ap.error("pass --reference from --generate")
    refs=json.loads(args.reference.read_text())
    if any(refs[k]["sha256"]!=v for k,v in signatures.items()):raise ValueError("reference template mismatch")
    data={}
    if args.divider is not None and args.library:ap.error("--divider requires the PL")
    with ExitStack() as stack:
        prepare=stack.enter_context(session(bitfile=args.bitfile,library=args.library,workers=args.workers))
        if args.divider is not None:stack.enter_context(lookup_clock(args.bitfile,args.divider))
        ordered=list(queries)
        if args.reverse:ordered.reverse()
        for k in ordered:
            start=perf_counter()
            run=prepare(queries[k]);prepare_s=perf_counter()-start
            times=[]
            want=refs[k]["answer"]
            for _ in range(args.repeats+1):
                start=perf_counter();v=run();times.append((perf_counter()-start)*1e6)
                if {key:v[key] for key in want}!=want:raise RuntimeError((k,want,v))
            # Resume boundaries around a carry, repeated sparse and dense masks.
            if k in ("p3_statorless8","scatter_dense","full_u64_min"):
                chunked=run(chunk_size=231)
                if any(v[key]!=chunked[key] for key in want):raise RuntimeError("chunking changed the answer")
                limited=run(max_candidates=9,chunk_size=3)
                if limited["exhaustive"]!=(want["candidates"]<=9):raise RuntimeError("prefix mislabeled")
                if k=="scatter_dense" and (limited["count"]!=9 or limited["minimum"]!=want["minimum"]):
                    raise RuntimeError("bad prefix result")
            data[k]=dict(sha256=signatures[k],answer=v,prepare_s=prepare_s,first_us=times[0],
                         samples_us=times[1:],median_us=median(times[1:]))
            args.output.write_text(json.dumps(data,indent=2)+"\n")
            print(k,v["count"],v["cycles"],round(median(times[1:]),2),flush=True)


if __name__=="__main__":main()
