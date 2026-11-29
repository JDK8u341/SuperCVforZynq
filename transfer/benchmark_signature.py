"""Rule-varying workloads for the bounded symbolic matcher on PL, CPU and CUDA."""
import argparse
from array import array
from contextlib import contextmanager
import ctypes as C
import hashlib
import json
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter

from transfer.benchmark import INT
from transfer.signature_search import encode,session
from transfer.signatures import MODES,signatures

U=C.c_uint32
W=C.c_uint64
P=C.POINTER(U)


def cases():
    for n,period,s in ((3,1,False),(3,2,False),(3,2,True),(4,1,False)):
        yield "int_{}x{}_p{}{}".format(n,n,period,"_statorless" if s else ""),array("I",encode(INT,n,n,period,s))
    rng=Random(7020)
    qs=array("I")
    for i in range(256):
        # Every bit selects one D4 class. Quiescent vacuum requires class zero to stay dead.
        mask=rng.getrandbits(102)&~1
        qs.extend((mask>>(32*k))&0xffffffff for k in range(4))
        qs.append((0,1,5,2)[i%4])
    yield "256_changing_rules",qs


@contextmanager
def native(dll):
    data=[[] for _ in range(5)]
    ranges=[]
    for n,p in MODES:
        rows=signatures(n,p)
        ranges.extend((len(data[0]),len(rows)))
        for a,b,w,s in rows:
            for lane,v in zip(data,(a&((1<<64)-1),a>>64,b&((1<<64)-1),b>>64,w|(s<<16))):
                lane.append(v)
    packed=(W*(5*len(data[0])))(*(v for lane in data for v in lane))
    bounds=(U*6)(*ranges)
    lib=C.CDLL(str(dll.resolve()))
    lib.sig_open.argtypes=[U,U,C.POINTER(W),P,U]; lib.sig_open.restype=C.c_void_p
    lib.sig_run.argtypes=[C.c_void_p,P,P];lib.sig_run.restype=C.c_int
    lib.sig_free.argtypes=[C.c_void_p];lib.sig_free.restype=None
    handles=[]
    def prepare(words):
        count=len(words)//5
        commands=(U*len(words)).from_buffer_copy(words)
        out=(U*count)()
        longest=max(ranges[2*(v&3)+1] for v in words[4::5])
        handle=lib.sig_open(count,len(data[0]),packed,bounds,longest)
        if not handle: raise RuntimeError("cannot prepare signature baseline")
        handles.append(handle)
        def run():
            if lib.sig_run(handle,commands,out): raise RuntimeError("signature baseline failed")
            return list(out),None
        return run
    try: yield prepare
    finally:
        for h in handles: lib.sig_free(h)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--dll",type=Path)
    args=p.parse_args()
    opened=perf_counter()
    with (native(args.dll) if args.dll else session()) as prepare:
        report={"open_s":perf_counter()-opened,"cases":{}}
        for name,words in cases():
            start=perf_counter()
            run=prepare(words)
            ready=perf_counter()
            expected,cycles=run()
            first=perf_counter()
            # Allow clocks to settle on accelerators before measuring short launches.
            warm_until=first+0.25
            while perf_counter()<warm_until:
                if run()[0]!=expected: raise ValueError("unstable warm-up result")
            samples=[]
            for _ in range(31):
                begin=perf_counter()
                values,_=run()
                samples.append(perf_counter()-begin)
                if values!=expected: raise ValueError("unstable signature count")
            rec=dict(prepare_s=ready-start,first_s=first-ready,samples_s=samples,median_s=median(samples),
                     counts=expected,cycles=cycles,sha256_le32=hashlib.sha256(array("I",expected).tobytes()).hexdigest())
            report["cases"][name]=rec
            args.output.write_text(json.dumps(report,indent=2)+"\n")
            print(name,expected[:2],rec["median_s"],flush=True)


if __name__=="__main__":
    main()
