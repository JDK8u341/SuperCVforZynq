"""Measure identical minimized transfers with resident buffers and a changing query height."""
import argparse
from array import array
from contextlib import contextmanager, ExitStack
import ctypes as C
import json
from pathlib import Path
from statistics import median
import time

from transfer.graph import compile_graph, walks
from transfer.search import session
from transfer.layered import schedule,bitfile as layered_bitfile

INT = "B2en3-an6n8/S2345a"
CASES = [
    ("life_still8","B3/S23",8,8,1,False),
    ("life_p2","B3/S23",5,10,2,False),
    ("life_statorless","B3/S23",8,8,2,True),
    ("int_still4",INT,4,4,1,False),
    ("int_still8",INT,8,8,1,False),
    ("int_p2",INT,3,5,2,False),
    ("int_statorless",INT,4,4,2,True),
]


@contextmanager
def native_engine(dll,use_layers=False,factored=False):
    lib=C.CDLL(str(dll.resolve()))
    ptr=C.POINTER(C.c_uint32)
    lib.transfer_open.argtypes=[C.c_int]*4+[ptr]*3
    lib.transfer_open.restype=C.c_void_p
    if use_layers:
        lib.transfer_open_layers.argtypes=[C.c_int]*4+[ptr]*5+[C.c_int]
        lib.transfer_open_layers.restype=C.c_void_p
    lib.transfer_free.argtypes=[C.c_void_p]
    lib.transfer_free.restype=None
    lib.transfer_run.argtypes=[C.c_void_p,C.POINTER(C.c_uint64)]
    handles=[]
    def prepare(rule,w,h,p,s,*,masks=()):
        functions=[]
        for phases in ([2,1] if p==2 and not s else [p]):
            steps=h
            if use_layers:
                layers,reflection=schedule(rule,w,h,phases,s,masks)
                if factored:
                    from transfer.factor import optimize,control
                    layers,reflection=optimize(layers,reflection,h)
                    steps=control(h,layers)
            else:
                if masks:raise ValueError("row masks require the layered backend")
                graph=compile_graph(rule,w,phases,s)
                layers,reflection=[graph["rows"]],graph["reflection"]
            rows=array("I");cols=array("I");pairs=array("I")
            sizes=array("I");offsets=array("I")
            for layer in layers:
                sizes.append(len(layer));offsets.append(len(rows))
                rows.append(len(cols))
                for row in layer:
                    cols.extend(c | weight<<15 for c,weight in row)
                    rows.append(len(cols))
            pairs.extend(a | b<<16 for a,b in reflection)
            buffers=[(C.c_uint32*len(buf)).from_buffer(buf) for buf in (rows,cols,pairs)]
            if use_layers:
                tables=[(C.c_uint32*len(t)).from_buffer(t) for t in (sizes,offsets)]
                handle=lib.transfer_open_layers(max(1,max(sizes)),len(cols),len(pairs),steps,*buffers,*tables,len(rows))
            else:
                handle=lib.transfer_open(len(rows)-1,len(cols),len(pairs),h,*buffers)
            if not handle: raise RuntimeError("cannot prepare native transfer")
            handles.append(handle)
            functions.append((handle,C.c_uint64()))
        def run():
            counts=[]
            for handle,word in functions:
                if lib.transfer_run(handle,C.byref(word))!=0: raise RuntimeError("native transfer failed")
                counts.append(word.value)
            return (counts[0]-(counts[1] if len(counts)==2 else int(not any(a for a,_ in masks))))%(1<<64),None
        return run
    try: yield prepare
    finally:
        for handle in handles: lib.transfer_free(handle)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--dll",type=Path)
    p.add_argument("--bitfile",type=Path)
    p.add_argument("--repeats",type=int,default=31)
    p.add_argument("--layered",action="store_true",help="Use depth-specific transfer instructions")
    p.add_argument("--factored",action="store_true",help="Factor common linear expressions in the layered program")
    args=p.parse_args()
    if args.factored:args.layered=True
    report={}
    for name,rule,w,h,p,s in CASES:
        compile_graph.cache_clear()
        with ExitStack() as stack:
            begin=time.perf_counter()
            bitfile=args.bitfile or (layered_bitfile() if args.layered else None)
            prepare=(stack.enter_context(native_engine(args.dll,args.layered,args.factored)) if args.dll else
                     stack.enter_context(session(bitfile,factored=args.factored) if bitfile else session()).prepare)
            opened=time.perf_counter()
            run=prepare(rule,w,h,p,s)
            prepared=time.perf_counter()
            counts,cycles=run()
            first=time.perf_counter()
            times=[]
            for _ in range(args.repeats):
                t=time.perf_counter()
                value,_=run()
                times.append(time.perf_counter()-t)
                if value!=counts: raise RuntimeError("unstable count")
            # Changing height exercises a distinct schedule on the layered backend.
            alternate=prepare(rule,w,h-1,p,s)()[0]
            graph=compile_graph(rule,w,p,s)
            def expected(height):
                total=walks(graph,height)
                sub=walks(compile_graph(rule,w,1,False),height) if p==2 and not s else 1
                return total-sub
            if counts!=expected(h) or alternate!=expected(h-1):
                raise RuntimeError((name,counts,expected(h),alternate,expected(h-1)))
            report[name]=dict(rule=rule,width=w,height=h,period=p,statorless=s,solutions=counts,
                alternate=alternate,colors=graph["colors"],states=graph["states"],active_cycles=cycles,
                open_s=opened-begin,prepare_s=prepared-opened,first_query_s=first-prepared,
                samples_s=times,median_s=median(times))
            print(name,counts,median(times),flush=True)
            args.output.write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":
    main()
