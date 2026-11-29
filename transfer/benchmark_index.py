"""Benchmark changing templates and verify the minimum witness independently."""
import argparse
from contextlib import ExitStack,contextmanager
import hashlib
import json
from pathlib import Path
from statistics import median
import subprocess
import tempfile
from time import perf_counter
from time import sleep

import numpy as np

from transfer.benchmark import INT
from transfer.rules import truth
from transfer.witness_index import inputs,session

CASES=[
    ("int_still4",INT,4,4,1,False),("int_p2_4",INT,4,4,2,False),
    ("int_no_stator",INT,4,4,2,True),("life_still4","B3/S23",4,4,1,False),
    ("life_empty3","B3/S23",3,3,3,False),("p4_no_stator","B345/S25",3,3,4,True),
    ("p3_no_stator","B2e3e4c/S0",3,3,3,True),("rectangle","B3/S23",4,3,2,False),
    ("dense4","B/S012345678",4,4,1,False)]
CAM_EDGES=[("cam_63","B2/S02",4,4,1,False),("cam_64","B2/S0124",4,4,1,False),
           ("cam_65","B2/S0345",4,4,1,False)]


def reference(rule,w,h,p,s):
    """Simulate all seeds simultaneously using nine independent spatial slices."""
    shape=sum(((1<<w)-1)<<(4*y) for y in range(h))
    enc=np.arange(1,shape+1,dtype=np.uint32)
    enc=enc[(enc&(~shape&65535))==0]
    state=np.zeros((len(enc),h+2,w+2),dtype=np.uint8)
    for y in range(h):
        for x in range(w):state[:,y+1,x+1]=(enc>>(4*y+x))&1
    initial=state.copy();common=state.copy()
    valid=np.ones(len(enc),dtype=bool)
    table=np.frombuffer(truth(rule),dtype=np.uint8)
    for t in range(1,p+1):
        pad=np.pad(state,((0,0),(1,1),(1,1)))
        addresses=np.zeros(state.shape,dtype=np.uint16)
        for y in range(3):
            for x in range(3):addresses+=pad[:,y:y+h+2,x:x+w+2].astype(np.uint16)<<(3*y+x)
        state=table[addresses]
        valid&=~(state[:,0,:].any(1)|state[:,-1,:].any(1)|state[:,:,0].any(1)|state[:,:,-1].any(1))
        valid&=(state==initial).all(axis=(1,2))==(t==p)
        common&=state
    if s:valid&=~common.any(axis=(1,2))
    return enc[valid]


def make_inputs(rng,shape,n):
    on=rng.randint(0,65536,n,dtype=np.uint32)&shape
    fixed=rng.randint(0,65536,n,dtype=np.uint32)&shape
    return (fixed&on)|((fixed&~on)<<16)


def expected(pins,solutions,shape=None):
    if shape is not None and len(solutions)==(1<<bin(shape).count("1"))-1:
        # Every nonzero subset is present. Only a forbidden all-dead result
        # needs its least unconstrained bit set.
        on=pins&65535;free=shape&~(pins>>16)
        return np.where(on,on,free&(~free+np.uint32(1))).astype(np.uint16)
    out=[]
    for v in pins.tolist():
        on=v&65535;off=v>>16
        matching=solutions[((solutions&on)==on)&((solutions&off)==0)]
        out.append(int(matching[0]) if len(matching) else 0)
    return np.asarray(out,dtype=np.uint16)

def simulate(iverilog,vvp,output,filtered,cam):
    from transfer.frontier import rule_words
    report={}
    rtl=Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        exe=folder/"sim"
        subprocess.run([iverilog,"-g2012","-s","tb","-Ptb.FILTER="+str(int(filtered or cam)),"-Ptb.CAM="+str(int(cam)),
            "-o",str(exe),str(rtl/"witness_index_tb.sv"),str(rtl/"witness_index.v"),
            str(rtl/"small_orbit.v")],check=True)
        for name,rule,w,h,p,s in CASES+(CAM_EDGES if cam else []):
            shape=sum(((1<<w)-1)<<(4*y) for y in range(h))
            pins=make_inputs(np.random.RandomState(87),shape,127)
            pins[:3]=[0,shape,shape<<16]
            wants=expected(pins,reference(rule,w,h,p,s),shape)
            for key,values in (("rule",rule_words(rule)),("pins",pins),("expect",wants)):
                (folder/(key+".hex")).write_text("".join("{:x}\n".format(int(v)) for v in values))
            mode=w|(h<<4)|(p<<8)|(int(s)<<11)
            result=subprocess.run([vvp,str(exe),"+mode={:x}".format(mode),"+dir="+folder.as_posix(),
                                   "+n=127"],capture_output=True,text=True,timeout=180,check=True)
            if "PASS" not in result.stdout:raise RuntimeError(result.stdout)
            report[name]=dict(templates=len(pins),solutions_hash=hashlib.sha256(wants.astype("<u2").tobytes()).hexdigest())
            output.write_text(json.dumps(report,indent=2)+"\n")
            print(name,"passed",flush=True)

def summarize(paths,output):
    runs=[json.loads(path.read_text()) for path in paths]
    summary={}
    for name,case in runs[0].items():
        batches={}
        if any(set(r)!=set(runs[0]) or r[name]["solution_count"]!=case["solution_count"] for r in runs):
            raise ValueError("different benchmark suites")
        for n,sample in case["batches"].items():
            repeats=[r[name]["batches"][n] for r in runs]
            if any(v["digest"]!=sample["digest"] for v in repeats):
                raise ValueError("different inputs or outputs: "+name)
            times=[v["median_us"] for v in repeats]
            batches[n]=dict(median_us=median(times),round_medians_us=times,digest=sample["digest"])
        summary[name]=dict(batches=batches,solution_count=case["solution_count"],
            median_build_s=median(r[name]["build_s"] for r in runs),files=[p.name for p in paths])
    output.write_text(json.dumps(summary,indent=2)+"\n")

@contextmanager
def lookup_clock(path,divider):
    from pynq import MMIO
    from transfer.clock_sweep import check_build
    fastest,_=check_build(path)
    if not fastest<=divider<=63:raise ValueError("requested divider outside timing-qualified range")
    slcr=MMIO(0xf8000000,4096)
    search=MMIO(0x43c00000,4096)
    original=slcr.read(0x170)
    if (slcr.read(0x108)>>12)&127!=30 or (original>>4)&3 or ((original>>8)&63)*((original>>20)&63)!=fastest:
        raise RuntimeError("overlay clock does not match the qualified IO PLL divider")
    if search.read(4)&1:raise RuntimeError("search engine is busy")
    word=(original&~((63<<8)|(63<<20)))|(divider<<8)|(1<<20)
    try:
        slcr.write(0x170,word)
        sleep(0.005)
        if slcr.read(0x170)!=word:raise RuntimeError("FCLK change failed")
        yield
    finally:
        slcr.write(0x170,original)
        if slcr.read(0x170)!=original:raise RuntimeError("FCLK restore failed")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path,help="Timing JSON, or the reference .npz when generating an oracle")
    ap.add_argument("--library",type=Path)
    ap.add_argument("--bitfile",type=Path,help="Override automatic PL index selection")
    ap.add_argument("--repeats",type=int,default=15)
    ap.add_argument("--generate-reference",action="store_true",help="Write independently evolved seeds and exit")
    ap.add_argument("--truth-file",type=Path,help="Reference data from --generate-reference")
    ap.add_argument("--sequential",action="store_true",help="Compare the deployed individual orbit search on the same masks")
    ap.add_argument("--buffers",action="store_true",help="Reuse an input and output array, including the copy of changing pins in the timed call")
    ap.add_argument("--borrow-input",action="store_true",help="Submit each current input array directly to a prepared output buffer")
    ap.add_argument("--reverse",action="store_true",help="Run cases in reverse order")
    ap.add_argument("--iverilog");ap.add_argument("--vvp",default="vvp")
    ap.add_argument("--filter",action="store_true",help="Simulate the sparse directory")
    ap.add_argument("--cam",action="store_true",help="Simulate the pipelined 64-seed lookup")
    ap.add_argument("--cam-edges",action="store_true",help="Check the 63, 64 and 65 witness strategy boundaries")
    ap.add_argument("--transport",choices=("auto","dma","dma-sync","mmio"),default="auto")
    ap.add_argument("--profile",action="store_true",help="Collect native phase times separately after timed batches")
    ap.add_argument("--lookup-divider",type=int,help="Run lookups at IO PLL / divider after the native-clock index build")
    ap.add_argument("--summarize",nargs="+",type=Path,help="Summarize identical lookup workloads across independent processes")
    args=ap.parse_args()
    if args.repeats<1:ap.error("repeats must be positive")
    if args.lookup_divider is not None and (args.library or args.sequential):ap.error("clock selection needs a PL index")
    if args.lookup_divider is not None and not args.bitfile:ap.error("--lookup-divider needs an explicit --bitfile")
    if args.borrow_input and not args.buffers:ap.error("--borrow-input requires --buffers")
    if args.sequential and args.buffers:ap.error("the single-query reference has no indexed buffers")
    if args.summarize:
        summarize(args.summarize,args.output)
        return
    if args.iverilog:
        simulate(args.iverilog,args.vvp,args.output,args.filter,args.cam)
        return
    cases=CAM_EDGES if args.cam_edges else CASES
    if args.generate_reference:
        answers={name:reference(rule,w,h,p,s).astype("<u2") for name,rule,w,h,p,s in cases}
        np.savez_compressed(args.output,**answers)
        print({name:len(values) for name,values in answers.items()})
        return
    result={}
    archives=np.load(args.truth_file,allow_pickle=False) if args.truth_file else {}
    for name,rule,w,h,p,s in (reversed(cases) if args.reverse else cases):
        solutions=archives[name] if name in archives else reference(rule,w,h,p,s)
        rng=np.random.RandomState(20261129)
        shape=sum(((1<<w)-1)<<(4*y) for y in range(h))
        t=perf_counter()
        if args.sequential:
            from transfer.frontier import session as single,ORBIT_BITFILE
            ctx=single(ORBIT_BITFILE)
        else:ctx=session(rule,w,h,p,s,library=args.library,bitfile=args.bitfile,transport=args.transport)
        record=dict(rule=rule,width=w,height=h,period=p,statorless=s,solution_count=len(solutions),batches={})
        with ExitStack() as stack:
            run=stack.enter_context(ctx)
            record["open_s"]=perf_counter()-t
            record["build_cycles"]=getattr(run,"build_cycles",None)
            record["build_s"]=getattr(run,"build_s",None)
            if args.lookup_divider is not None:
                stack.enter_context(lookup_clock(args.bitfile,args.lookup_divider))
                record["lookup_divider"]=args.lookup_divider
            for n in (1,8,32,128):
                batches=[inputs(make_inputs(rng,shape,n)) for _ in range(args.repeats+1)]
                wants=[expected(pins,solutions,shape) for pins in batches]
                times=[]
                digest=hashlib.sha256()
                if args.buffers:feed,launch=run.buffers(n)
                for pins,want in zip(batches,wants):
                    if args.sequential:
                        def prep(mask):
                            on,off=mask&65535,mask>>16
                            def coords(v):return [[x,y] for y in range(h) for x in range(w) if v>>(4*y+x)&1]
                            return run.prepare_first(dict(rule=rule,width=w,height=h,period=p,statorless=s,
                                                          on=coords(on),off=coords(off)))
                        tasks=[prep(v) for v in pins.tolist()]
                        start=perf_counter()
                        values=[task()[0] or 0 for task in tasks]
                        got=np.asarray([sum(((v>>(8*y))&15)<<(4*y) for y in range(h))
                                        for v in values],dtype=np.uint16)
                    elif args.borrow_input:
                        start=perf_counter();got=launch(pins)
                    elif args.buffers:
                        start=perf_counter();feed[:]=pins;got=launch()
                    else:
                        start=perf_counter();got=run(pins)
                    times.append((perf_counter()-start)*1e6)
                    if not np.array_equal(want,got):raise RuntimeError((name,n,pins.tolist(),want.tolist(),got.tolist()))
                    digest.update(pins.astype("<u4").tobytes());digest.update(got.astype("<u2").tobytes())
                record["batches"][n]=dict(median_us=median(times[1:]),samples_us=times[1:],
                    verified_pairs=len(batches)*n,digest=digest.hexdigest())
                if args.profile:
                    if not args.buffers or args.library:ap.error("--profile needs board --buffers")
                    measurements=[]
                    for pins,want in zip(batches[1:],wants[1:]):
                        feed[:]=pins
                        measurements.append(launch.profile())
                        if not np.array_equal(got,want):raise RuntimeError("profile result mismatch")
                    keys=("write_us","start_wait_us","read_us","search_cycles")
                    record["batches"][n]["profile_medians"]=dict(zip(keys,map(median,zip(*measurements))))
            if not args.sequential:
                # The error path must not poison the resident index.
                for invalid in (0x10001,):
                    try:run([invalid])
                    except ValueError:pass
                    else:raise RuntimeError("conflicting template accepted")
                if run([0])[0]!=(solutions[0] if len(solutions) else 0):raise RuntimeError("failed recovery")
                for n in (1,3,31,63,65,127):
                    pins=make_inputs(rng,shape,n)
                    if not np.array_equal(run(pins),expected(pins,solutions,shape)):raise RuntimeError("batch tail")
                # Fix every cell for every possible starting grid. This tests
                # every address in the bitmap, including all zeros and bit 65535.
                seeds=np.arange(shape+1,dtype=np.uint32)
                seeds=seeds[(seeds&(~shape&65535))==0]
                valid=np.zeros(65536,dtype=np.uint16)
                valid[solutions]=solutions
                for j in range(0,len(seeds),128):
                    raw=seeds[j:j+128]
                    if not np.array_equal(run(raw|((shape^raw)<<16)),valid[raw]):
                        raise RuntimeError((name,"complete membership check",j))
                record["all_pinned_seeds_checked"]=len(seeds)
        result[name]=record
        args.output.write_text(json.dumps(result,indent=2)+"\n")
        print(name,round(record["open_s"],4),[round(v["median_us"],2) for v in record["batches"].values()],flush=True)


if __name__=="__main__":main()
