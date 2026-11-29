"""Measure time to one verified witness (or a proof that no witness exists)."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile
from time import perf_counter

from transfer.benchmark import INT
from transfer.first import session as desktop
from transfer.frontier import masks,replay,rule_bytes,session


CASES=[
    ("int8_still",dict(rule=INT,width=8,height=8,period=1),True),
    ("int8_pins",dict(rule=INT,width=8,height=8,period=1,on=[[2,2]],off=[[6,5]]),True),
    ("int4_p2",dict(rule=INT,width=4,height=4,period=2),True),
    ("life3_p2",dict(rule="B3/S23",width=3,height=3,period=2),True),
    ("life3_p3",dict(rule="B3/S23",width=3,height=3,period=3),False),
    ("p4_nostator",dict(rule="B345/S25",width=3,height=3,period=4,statorless=True),True),
    ("int3_nostator",dict(rule=INT,width=3,height=3,period=2,statorless=True),True),
]


def summarize(paths,output):
    """Aggregate independent benchmark processes without pooling their samples."""
    runs=[json.loads(path.read_text()) for path in paths]
    first=runs[0]
    if any(set(run)!=set(first) for run in runs):
        raise ValueError("each input must cover identical workloads")
    combined={}
    for name,baseline in first.items():
        samples=[run[name] for run in runs]
        if any(s["spec"]!=baseline["spec"] or s["found"]!=baseline["found"] for s in samples):
            raise ValueError("incompatible workload: "+name)
        medians=[s["median_us"] for s in samples]
        combined[name]=dict(spec=baseline["spec"],found=baseline["found"],median_us=median(medians),
                            round_medians_us=medians,rounds=[p.name for p in paths])
    output.write_text(json.dumps(combined,indent=2)+"\n")


def checked(q,seed):
    w,h,p=q["width"],q["height"],q["period"]
    return replay(seed,w,h,p,q.get("statorless",False),rule_bytes(q["rule"]),*masks(q,w,h))[0]


@contextmanager
def pl(prepared=False,farm=False,first=False,orbit=False):
    from transfer.frontier import BITFILE,FARM_BITFILE,ORBIT_BITFILE
    with session(ORBIT_BITFILE if orbit else FARM_BITFILE if farm else BITFILE) as submit:
        ready={}
        def run(q):
            if first:
                key=id(q)
                if key not in ready:ready[key]=submit.prepare_first(q)
                seed,cycles=ready[key]()
                return ([(seed>>(8*y))&255 for y in range(q["height"])] if seed is not None else None),cycles
            if prepared:
                key=id(q)
                if key not in ready:ready[key]=submit.prepare(dict(q,limit=1))
                items=list(ready[key]())
            else:items=list(submit(dict(q,limit=1)))
            return (items[0]["rows"] if len(items)==2 else None),items[-1]["active_cycles"]
        yield run


def rust_config(q,folder):
    config={k:q[k] for k in ("width","height","period")}
    config["rule_string"]=q["rule"]
    config["known_cells"]=[dict(coord=[x,y,0],state=state)
                           for key,state in (("on",1),("off",0)) for x,y in q.get(key,[])]
    path=folder/"query.json"
    path.write_text(json.dumps(config))
    return path


def rust(exe,q,folder):
    path=rust_config(q,folder)
    res=subprocess.run([str(exe),"-C",str(path)],capture_output=True,text=True,timeout=20)
    if res.returncode==1 and "Not found." in res.stderr:return None,None
    res.check_returncode()
    return rust_rows(res.stdout,q),None


def rust_rows(rle,q):
    header,*rows=rle.strip().splitlines()
    if header.lower()!="x = {}, y = {}, rule = {}".format(q["width"],q["height"],q["rule"]).lower():
        raise ValueError(header)
    body="".join(rows)
    if not re.fullmatch(r"(?:[0-9]*[ob.$])+!",body):raise ValueError(body)
    seed=x=y=0
    for digits,ch in re.findall(r"([0-9]*)([ob.$])",body):
        n=int(digits or 1)
        if ch=="$":y+=n;x=0
        else:
            if ch=="o":
                if x+n>q["width"] or y>=q["height"]:raise ValueError("RLE exceeds box")
                seed|=((1<<n)-1)<<(8*y+x)
            x+=n
    return checked(q,seed)


def lls(exe,q):
    w,h,p=q["width"],q["height"],q["period"]
    fixed={tuple(xy):str(value) for key,value in (("on",1),("off",0)) for xy in q.get(key,[])}
    layers=[]
    for t in range(p):
        layers.append("\n".join(",".join(fixed.get((x,y),"cell{}_{}_{}".format(t,y,x)) if not t else
                                         "cell{}_{}_{}".format(t,y,x) for x in range(w)) for y in range(h)))
    cmd=[str(exe),"--background","vacuum","-r",q["rule"],"-p",">=1","-M","2","-S","picosat","--csv","-v","1"]
    if p>1:cmd.extend(["-c","0",str(2 if p==4 else 1)])
    res=subprocess.run(cmd,input="\n\n".join(layers+layers[:1])+"\n",cwd=exe.parent,
                       capture_output=True,text=True,timeout=30,check=True)
    lines=[line.strip() for line in res.stdout.splitlines() if line.strip()]
    if lines==["Unsatisfiable"]:return None,None
    if not lines or lines[0].lower()!=("rule = "+q["rule"]).lower():raise ValueError(lines[:3])
    seed=0
    for y,line in enumerate(lines[1:h+3],-1):
        values=[x.strip() for x in line.split(",")]
        if len(values)!=w+2 or set(values)-{"0","1"}:raise ValueError(values)
        for x,bit in enumerate(values,-1):
            if bit=="1":
                if not (0<=x<w and 0<=y<h):raise ValueError("nonvacuum border")
                seed|=1<<(8*y+x)
    return checked(q,seed),None


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    ap.add_argument("--summarize",type=Path,nargs="+",help="Aggregate repeated measurements from the same backend")
    g=ap.add_mutually_exclusive_group()
    g.add_argument("--dll",type=Path);g.add_argument("--rust",type=Path);g.add_argument("--lls",type=Path)
    g.add_argument("--old",action="store_true",help="Measure the prior PL count plus ARM reconstruction entry point")
    g.add_argument("--rust-library",type=Path,help="Use the in-process timing adapter built against rlifesrc-lib")
    ap.add_argument("--repeats",type=int,default=15)
    ap.add_argument("--prepared",action="store_true",help="Keep validated PL query descriptors across submissions")
    ap.add_argument("--first",action="store_true",help="Use the resident single-witness API")
    ap.add_argument("--farm",action="store_true",help="Use the parallel temporal-prefix overlay")
    ap.add_argument("--orbit",action="store_true",help="Use the spatially parallel small-box overlay")
    ap.add_argument("--reverse",action="store_true",help="Visit workloads in reverse order")
    args=ap.parse_args()
    if args.summarize:
        summarize(args.summarize,args.output)
        return
    from contextlib import ExitStack
    report={}
    with ExitStack() as stack:
        begin=perf_counter()
        if args.old:
            from exact.query import search_exact
            def run(q):
                records=list(search_exact(dict(q,limit=1),engine="pl-factored"))
                return (records[0]["rows"] if len(records)>1 else None),records[-1]["active_cycles"]
        elif args.rust or args.rust_library:
            folder=Path(stack.enter_context(tempfile.TemporaryDirectory()))
            run=lambda q:rust(args.rust.resolve(),q,folder)
        elif args.lls:run=lambda q:lls(args.lls.resolve(),q)
        elif args.dll:
            first=stack.enter_context(desktop(args.dll,args.orbit))
            run=lambda q:(first(q),None)
        else:run=stack.enter_context(pl(args.prepared,args.farm,args.first,args.orbit))
        open_s=perf_counter()-begin
        for name,q,expected in (reversed(CASES) if args.reverse else CASES):
            if args.orbit and max(q["width"],q["height"])>4:continue
            if args.old and q["period"]>2:continue
            if (args.lls or args.rust or args.rust_library) and q.get("statorless"):continue
            durations=[];clocks=[];witnesses=[]
            if args.rust_library:
                path=rust_config(q,folder)
                samples=json.loads(subprocess.check_output([str(args.rust_library.resolve()),str(path),
                                   str(args.repeats+1)],text=True,timeout=60))
                for sample in samples:
                    if (sample["rle"] is not None)!=expected:raise RuntimeError(name)
                    if expected:witnesses.append(rust_rows(sample["rle"],q))
                total=[v["total_ns"]/1000 for v in samples]
                report[name]=dict(spec=q,found=expected,median_us=median(total[1:]),
                                  first_us=total[0],samples_us=total[1:],
                                  median_search_rle_us=median(s["search_rle_ns"]/1000 for s in samples[1:]),
                                  sample_witness=witnesses[0] if expected else None)
                args.output.write_text(json.dumps(report,indent=2)+"\n")
                print(name,report[name]["median_us"],flush=True)
                continue
            for _ in range(args.repeats+1):
                begin=perf_counter()
                rows,ticks=run(q)
                durations.append(perf_counter()-begin)
                if (rows is not None)!=expected:raise RuntimeError((name,expected,rows))
                if rows is not None:
                    checked(q,sum(v<<(8*y) for y,v in enumerate(rows)))
                    witnesses.append(rows)
                if ticks is not None:clocks.append(ticks)
            report[name]=dict(spec=q,session_open_s=open_s,first_s=durations[0],samples_s=durations[1:],
                              median_us=median(durations[1:])*1e6,cycles=clocks,found=expected,
                              sample_witness=witnesses[0] if witnesses else None)
            args.output.write_text(json.dumps(report,indent=2)+"\n")
            print(name,report[name]["median_us"],flush=True)

if __name__=="__main__":main()
