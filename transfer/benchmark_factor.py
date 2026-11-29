"""Compare original and factored programs in one process and the same overlay."""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from transfer.benchmark import INT,native_engine
from transfer.graph import compile_graph,walks
from transfer import layered
from transfer.pack import write_program,read_program
from transfer.search import session


CASES=[
    ("int8",INT,8,8,{}),
    ("life8","B3/S23",8,8,{}),
    ("int7",INT,8,7,{}),
    ("int8_pinned",INT,8,8,{"on":[(0,1),(7,6)],"off":[(2,2),(5,5)]}),
]


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    ap.add_argument("--dll",type=Path)
    ap.add_argument("--compile",action="store_true",help="Write the portable programs for these queries")
    args=ap.parse_args()
    report={}
    for name,rule,w,h,spec in CASES:
        masks=layered.fixed_rows(spec,w,h) if spec else ()
        if args.compile:
            begin=perf_counter()
            if masks:write_program(rule,w,1,False,height=h,masks=masks)
            path=write_program(rule,w,1,False,height=h,factored=True,masks=masks)
            code,edges=read_program(rule,w,1,False,height=h,factored=True,masks=masks)
            plain,_=read_program(rule,w,1,False,height=h,masks=masks)
            report[name]=dict(old_words=len(plain),words=len(code),edges=edges,
                              join_words=len(code)-edges,compile_and_read_s=perf_counter()-begin,
                              sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            with ExitStack() as stack:
                prepare=[]
                if args.dll:
                    for factored in (False,True):
                        prepare.append(stack.enter_context(native_engine(args.dll,True,factored)))
                else:
                    engine=stack.enter_context(session(layered.bitfile()))
                    # Share the board lock and clock, keep the two DMA programs separate.
                    from transfer.search import Session
                    extra=Session(engine.device,engine.allocate,True,True)
                    def close_extra():
                        if engine.device.read(4)&1:
                            # The enclosing session quiesces the shared AXI master.
                            engine.loaded.update({("factored",k):v for k,v in extra.loaded.items()})
                        else:
                            for buf,_,_,_ in extra.loaded.values():buf.freebuffer()
                        extra.closed=True
                    stack.callback(close_extra)
                    prepare=[engine.prepare,extra.prepare]
                runs=[];cost=[]
                for fn in prepare:
                    start=perf_counter()
                    runs.append(fn(rule,w,h,1,False,masks=masks))
                    cost.append(perf_counter()-start)
                refs=[run()[0] for run in runs]
                if refs[0]!=refs[1]:raise RuntimeError((name,refs))
                if not masks and refs[0]!=walks(compile_graph(rule,w),h)-1:
                    raise RuntimeError("unmasked count disagrees with graph")
                samples=[[],[]];cycles=[[],[]]
                for i in range(62):
                    for j in (i%2,1-i%2):
                        start=perf_counter()
                        result,ticks=runs[j]()
                        samples[j].append(perf_counter()-start)
                        if result!=refs[0]:raise RuntimeError((name,i,result))
                        if ticks is not None:cycles[j].append(ticks)
                report[name]=dict(rule=rule,width=w,height=h,spec=spec,count=refs[0],prepare_s=cost,
                                  samples_s=samples,cycles=cycles,median_us=[median(s)*1e6 for s in samples])
        args.output.write_text(json.dumps(report,indent=2)+"\n")
        print(name,report[name].get("median_us",report[name].get("words")),flush=True)


if __name__=="__main__":main()
