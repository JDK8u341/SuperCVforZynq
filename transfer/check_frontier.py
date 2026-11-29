"""Compare complete PL/RTL seed sets to direct evolution, including exterior births."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import subprocess
import tempfile

from transfer.benchmark import INT
from transfer.check import brute
from transfer.frontier import masks,rule_words,session


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--iverilog");parser.add_argument("--vvp")
    parser.add_argument("--farm",action="store_true")
    parser.add_argument("--orbit",action="store_true")
    args=parser.parse_args()
    report=[]
    from transfer.frontier import BITFILE,FARM_BITFILE,ORBIT_BITFILE
    with tempfile.TemporaryDirectory() as td, (nullcontext(None) if args.iverilog else
            session(ORBIT_BITFILE if args.orbit else FARM_BITFILE if args.farm else BITFILE)) as board:
        sim=Path(td)/"sim"
        rtl=Path(__file__).parent
        if args.iverilog:
            subprocess.run([args.iverilog,"-g2012","-s","tb","-Ptb.FARM="+str(2 if args.orbit else int(args.farm)),
                            "-o",str(sim),str(rtl/"frontier_core.v"),str(rtl/"frontier_farm.v"),
                            str(rtl/"small_orbit.v"),str(rtl/"frontier_tb.sv")],check=True)
        for rule,w,h,p,s in ((INT,3,3,1,False),(INT,3,3,2,False),(INT,3,3,2,True),
                              (INT,3,3,3,True),(INT,3,3,4,True),
                              ("B3/S23",3,3,2,True),("B/S012345678",2,3,1,False),
                              ("B345/S25",3,3,4,True),("B345/S25",3,3,4,False),
                              ("B2e3e4c/S0",3,3,3,True),
                              ("B1/S",3,2,3,False),("B/S",1,1,1,False)):
            reference=brute(rule,w,h,p,s)
            for spec in ({},{"on":[(0,0)],"off":[(w-1,h-1)]} if w*h>1 else {"off":[(0,0)]}):
                on,off=masks(spec,w,h)
                expected={sum(((seed>>(y*w+x))&1)<<(8*y+x) for y in range(h) for x in range(w))
                          for seed in reference}
                expected={seed for seed in expected if seed&on==on and not seed&off}
                query=dict(spec,rule=rule,width=w,height=h,period=p,statorless=s)
                if board:
                    results=list(board(query))
                    found=[sum(v<<(8*y) for y,v in enumerate(r["rows"])) for r in results[:-1]]
                    last=results[-1]
                    assert last["exhaustive"] and last["solutions"]==len(found)
                    cycles=last["active_cycles"]
                else:
                    lut=Path(td)/"lut.mem"
                    lut.write_text("".join("{:08x}\n".format(v) for v in rule_words(rule)))
                    cfg=w|(h<<4)|(p<<8)|(int(s)<<11)
                    out=subprocess.check_output([args.vvp,str(sim),"+file="+lut.as_posix(),
                        "+cfg={:x}".format(cfg),"+on={:x}".format(on),"+off={:x}".format(off),"+budget=73"],text=True)
                    found=[int(line.split()[1],16) for line in out.splitlines() if line.startswith("MATCH")]
                    cycles=int(next(line.split()[1] for line in out.splitlines() if line.startswith("DONE")))
                if len(found)!=len(expected) or set(found)!=expected:
                    raise RuntimeError((query,sorted(set(found)^expected),len(found),len(expected)))
                report.append(dict(query=query,count=len(found),cycles=cycles))
                print(rule,p,s,len(found),cycles,flush=True)
        if board:
            limited=list(board(dict(rule=INT,width=4,height=4,period=4,max_cycles=23)))
            assert limited[-1]["stop"]=="max_cycles" and not limited[-1]["exhaustive"]
    args.output.write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":main()
