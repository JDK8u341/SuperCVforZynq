"""Change midpoint cell constraints on every query, including across measured batches."""
import argparse
from contextlib import contextmanager
import ctypes as C
import hashlib
import json
from pathlib import Path
import random
from statistics import median
from time import perf_counter

import numpy as np

from transfer.benchmark import INT
from transfer.graph import compile_graph
from transfer.seam import P,U,session


def workload(repeats,batch):
    rng=random.Random(702016)
    queries=np.zeros((repeats,batch,2),dtype="u4")
    for b in range(repeats):
        for i in range(batch):
            a,bits=rng.getrandbits(8),rng.getrandbits(8)
            pinned=255 if i%3 else rng.getrandbits(8)
            partial=rng.getrandbits(8)
            on,off=a&pinned,(255^a)&pinned
            on2,off2=bits&partial,(255^bits)&partial
            if (b+i)%2:on,off,on2,off2=on2,off2,on,off
            queries[b,i]=(on<<10|on2,off<<10|off2)
    return queries


def prefix_table(rule,w,h):
    # Independent full-width DP. It uses the original graph; no layered
    # equivalences or bitstream instruction encoding enter this baseline.
    graph=compile_graph(rule,w,1,False,keep_tags=True)
    v=[int(i==graph["root"]) for i in range(len(graph["rows"]))]
    for _ in range((h+3)//2):
        previous,v=v,[sum(v[c]*weight for c,weight in row) for row in graph["rows"]]
    mirror=previous if h%2 else v
    buckets=[0]*(1<<(2*w))
    for (a,b),tag in zip(graph["reflection"],graph["tags"]):
        buckets[(tag>>10)<<w | (tag&1023)]+=v[a]*mirror[b]
    values=np.array([v% (1<<64) for v in buckets],dtype="u8").reshape(1<<w,1<<w)
    prefix=np.zeros((2,len(buckets)+1),dtype="u8")
    prefix[0,1:]=values.ravel().cumsum(dtype="u8")
    prefix[1,1:]=values.T.ravel().cumsum(dtype="u8")
    return prefix,values


@contextmanager
def native(dll,rule,w,h,batch,marginal=False):
    if marginal:
        from transfer.marginal import table
        data=table(rule,w,h)
    else:data,_=prefix_table(rule,w,h)
    lib=C.CDLL(str(dll.resolve()))
    W=C.POINTER(C.c_uint64)
    start=lib.marginal_open if marginal else lib.seam_open
    query=lib.marginal_run if marginal else lib.seam_query
    release=lib.marginal_free if marginal else lib.seam_free
    start.argtypes=[U,U,W];start.restype=C.c_void_p
    query.argtypes=[C.c_void_p,P,W]
    release.argtypes=[C.c_void_p];release.restype=None
    handle=start((1<<w)-1 if marginal else w,batch,data.ctypes.data_as(W))
    if not handle:raise RuntimeError("native initialization failed")
    def run(masks):
        answers=np.empty(batch,dtype="u8")
        if query(handle,masks.ctypes.data_as(P),answers.ctypes.data_as(W)):
            raise RuntimeError("native query failed")
        return answers,None
    try:yield run
    finally:release(handle)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path);ap.add_argument("--dll",type=Path)
    ap.add_argument("--marginal",action="store_true",help="Use the four-bank resident midpoint histogram")
    ap.add_argument("--expected",type=Path,help="Output of independent desktop validation")
    args=ap.parse_args()
    board=session
    if args.marginal:
        from transfer.marginal import session as board
    report={}
    for batch in (1,128):
        queries=workload(32,batch)
        start=perf_counter()
        with (native(args.dll,INT,8,8,batch,args.marginal) if args.dll else board(INT,8,8)) as run:
            opened=perf_counter()
            all_values=[];samples=[];ticks=[]
            for masks in queries:
                begin=perf_counter()
                result,cycles=run(masks)
                samples.append(perf_counter()-begin)
                all_values.append(result)
                if cycles is not None:ticks.append(cycles.tolist() if hasattr(cycles,"tolist") else cycles)
        got=np.stack(all_values)
        digest=hashlib.sha256(got.astype("<u8").tobytes()).hexdigest()
        if args.expected:
            if digest!=json.loads(args.expected.read_text())[str(batch)]["sha256"]:raise ValueError("wrong answers")
        else:
            _,table=prefix_table(INT,8,8)
            columns=np.arange(256)
            for j,bank in enumerate(queries):
                for i,(on,off) in enumerate(bank):
                    on,off=int(on),int(off)
                    upper=columns[(columns&(on>>10)==(on>>10))&(columns&(off>>10)==0)]
                    lower=columns[(columns&(on&1023)==(on&1023))&(columns&(off&1023)==0)]
                    expected=int(table[np.ix_(upper,lower)].sum())-int(not on)
                    if expected!=int(got[j,i]):raise ValueError((j,i,expected,got[j,i]))
        report[str(batch)]=dict(open_prepare_s=opened-start,first_batch_s=samples[0],samples_s=samples[1:],
            median_s=median(samples[1:]),sha256=digest,cycles=ticks,query_count=int(got.size),
            nonzero=int(np.count_nonzero(got)),unique_inputs=len(set(map(tuple,queries.reshape(-1,2).tolist()))))
        args.output.write_text(json.dumps(report,indent=2)+"\n")
        print(batch,report[str(batch)]["median_s"],digest,flush=True)


if __name__=="__main__":
    main()
