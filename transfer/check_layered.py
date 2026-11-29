"""Validate layer schedules, both phase-zero boundaries and streamed RTL under stalls."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from transfer.benchmark import INT
from transfer.check import brute
from transfer.graph import compile_graph,walks
from transfer.layered import fixed_rows,program,schedule
from transfer.search import witnesses
from transfer import factor


def evaluate(layers,pairs,height):
    prev=[1]
    for rows in layers:
        current=[sum(prev[c]*w for c,w in row) for row in rows]
        other,prev=prev,current
    return sum(prev[a]*(other if height%2 else prev)[b] for a,b in pairs)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--iverilog");ap.add_argument("--vvp")
    ap.add_argument("--fast",action="store_true",help="Simulate the high-frequency DSP pipeline")
    ap.add_argument("--input-register",action="store_true",help="Include the extra HP0 input stage")
    args=ap.parse_args()
    # Force a dictionary layer and vary its numerical input. A compiler which
    # substitutes known frontier values cannot pass this test.
    from random import Random
    rng=Random(7020)
    rows=[tuple((c,1) for c in list(range(12))+[12+i,128+i]) for i in range(96)]
    before,after=factor.split(rows)
    for _ in range(32):
        src=[rng.getrandbits(32) for _ in range(224)]
        def step(layer,source):return [sum(source[c]*w for c,w in r)&0xffffffff for r in layer]
        assert step(rows,src)==step(after,step(before,src))
    # Equal operands of a self-product need two factors; a doubled large
    # half-count would silently wrap before multiplication in the PL.
    for weight in (1,(1<<31)-1,1<<31):
        layers=[[((0,weight),),((0,1),)]]
        pairs=[(0,0)]*96+[(0,1)]*96+[(1,0)]*96
        folded,joins=factor.fold_reflections(layers,pairs)
        assert evaluate(layers,pairs,2)==evaluate(folded,joins,2)
        assert max(r[0][1] for r in folded[-1])<1<<32
    checks=0
    for rule in (INT,"B3/S23","B/S012345678","B/S"):
        for w,h in ((1,1),(3,2),(2,3),(3,3)):
            for p,s in ((1,False),(2,False),(2,True)):
                seeds=brute(rule,w,h,p,s)
                fixed=brute(rule,w,h,1,False)
                for on,off in (([],[]),([(w-1,h-1)],[]),([],[(0,0)]),
                               ([(0,0)],[(w-1,h-1)]) if w*h>1 else ([],[(0,0)])):
                    spec=dict(on=on,off=off)
                    masks=fixed_rows(spec,w,h)
                    short,long=sorted((w,h))
                    def matches(seed):
                        return (all(seed>>(y*w+x)&1 for x,y in on) and
                                not any(seed>>(y*w+x)&1 for x,y in off))
                    expected={i for i in seeds if matches(i)}
                    raw=evaluate(*schedule(rule,short,long,p,s,masks),long)
                    sub=sum(matches(i) for i in fixed)+int(not on) if p==2 and not s else int(not on)
                    assert raw-sub==len(expected),(rule,w,h,p,s,spec,raw,sub,len(expected))
                    layers,pairs=factor.optimize(*schedule(rule,short,long,p,s,masks),long)
                    assert evaluate(layers,pairs,factor.control(long,layers))==raw
                    actual={sum(r<<(w*y) for y,r in enumerate(hit["rows"])) for hit in witnesses(rule,w,h,p,s,masks)}
                    assert actual==expected
                    checks+=1
    print(checks,"count and witness-set comparisons passed",flush=True)
    if not args.iverilog:return
    rtl=Path(__file__).parent
    with tempfile.TemporaryDirectory() as td:
        sim=Path(td)/"sim"
        subprocess.run([args.iverilog,"-g2012","-s","tb","-Ptb.LAYERED=1",f"-Ptb.FAST={int(args.fast)}",
                        f"-Ptb.INPUT_REG={int(args.input_register)}","-o",str(sim),
                        str(rtl/"core.v"),str(rtl/"tb.sv")],check=True)
        for rule,w,h,p,s,spec in ((INT,4,4,1,False,{}),(INT,3,5,2,False,{"on":[[0,0]]}),
            ("B3/S23",5,10,2,False,{}),("B/S012345678",2,32,1,False,{}),
            ("B/S",2,3,1,False,{"on":[[1,0]]})):
            layers,pairs=schedule(rule,w,h,p,s,fixed_rows(spec,w,h))
            raw=evaluate(layers,pairs,h)
            if not spec:assert raw==walks(compile_graph(rule,w,p,s),h)
            code,split=program(layers,pairs)
            mem=Path(td)/"code.mem"
            mem.write_text("".join(f"{x:016x}\n" for x in code))
            subprocess.run([args.vvp,str(sim),f"+file={mem.as_posix()}",f"+edges={split}",
                            f"+joins={len(code)-split}",f"+height={h}",f"+expect={raw%(1<<64):016x}"],check=True)


if __name__=="__main__":
    main()
