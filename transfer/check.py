"""Independent direct evolution of every seed in small boxes and optional RTL replay."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

from transfer.benchmark import INT
from transfer.graph import compile_graph,program,walks
from transfer.rules import truth
from transfer.search import witnesses


def brute(rule,w,h,p,s):
    table=truth(rule)
    result=set()
    for seed in range(1,1<<(w*h)):
        initial={(i%w,i//w) for i in range(w*h) if seed>>i&1}
        state=initial
        common=set(initial)
        for t in range(1,p+1):
            prev=state
            state=set()
            for y in range(-1,h+1):
                for x in range(-1,w+1):
                    location=sum(1<<(4+dx+3*dy) for dy in (-1,0,1) for dx in (-1,0,1)
                                 if (x+dx,y+dy) in prev)
                    if table[location]: state.add((x,y))
            if any(not(0<=x<w and 0<=y<h) for x,y in state): break
            common.intersection_update(state)
            if (state==initial)!=(t==p) or (s and t==p and common): break
        else: result.add(seed)
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--iverilog");ap.add_argument("--vvp")
    args=ap.parse_args()
    assert hashlib.sha256(truth(INT)).hexdigest()=="22d5a8e4c502f59fd7c554e35f821e4dbb7a446a78359efec413babe5053f6f3"
    for rule in (INT,"B3/S23","B/S012345678","B1c2-a/S3n"):
        for w,h in ((2,3),(3,2),(3,3)):
            for p,s in ((1,False),(2,False),(2,True)):
                ref=brute(rule,w,h,p,s)
                actual={sum(r<<(w*y) for y,r in enumerate(z["rows"])) for z in witnesses(rule,w,h,p,s)}
                n=walks(compile_graph(rule,w,p,s),h)-(walks(compile_graph(rule,w),h) if p==2 and not s else 1)
                assert actual==ref and n==len(ref),(rule,w,h,p,s,n,len(ref))
    print("36 exact count and witness-set comparisons passed.")
    if not args.iverilog: return
    rtl=Path(__file__).parent
    with tempfile.TemporaryDirectory() as td:
        tb=Path(td)/"sim"
        subprocess.run([args.iverilog,"-g2012","-s","tb","-o",str(tb),str(rtl/"core.v"),str(rtl/"tb.sv")],check=True)
        for rule,w,h,p,s in ((INT,4,4,1,False),(INT,4,5,1,False),("B3/S23",5,10,2,False),
                             ("B/S012345678",2,32,1,False)):
            graph=compile_graph(rule,w,p,s)
            code,split=program(graph)
            mem=Path(td)/"inputs.mem"
            mem.write_text("".join(f"{x:016x}\n" for x in code))
            subprocess.run([args.vvp,str(tb),f"+file={mem.as_posix()}",f"+edges={split}",
                            f"+joins={len(code)-split}",f"+height={h}",
                            f"+expect={walks(graph,h)%(1<<64):016x}"],check=True)

if __name__=="__main__":
    main()
