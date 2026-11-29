"""Reuse two PL frontiers across fresh phase-zero queries on the two midpoint rows."""
from contextlib import contextmanager
import ctypes as C
from pathlib import Path

from transfer import layered
from transfer.pack import read_program
from transfer.search import _mmio,hardware,validate

BITFILE=Path(__file__).resolve().parent/"output"/"seam.bit"
U=C.c_uint32
P=C.POINTER(U)


class _Index(C.Structure):
    _fields_=[(name,U) for name in ("base","edges","joins","alternate","n","all","height")]+[("tags",P*2)]

class _Submit(C.Structure):
    _fields_=[("register",C.c_void_p),("index",C.POINTER(_Index)),("cold",U),("remove_empty",U)]


def encode(width,height,spec):
    """Map board coordinates to the two rows at the join, including transposed boxes."""
    masks=layered.fixed_rows(spec,width,height)
    h=max(width,height)
    first=(h+2)//2-2
    if any((a or b) and not first<=i<=first+1 for i,(a,b) in enumerate(masks)):
        raise ValueError("seam queries accept fixed cells only on the two midpoint rows")
    lo=masks[first] if masks and first>=0 else (0,0)
    hi=masks[first+1] if masks else (0,0)
    return (lo[0]<<10)|hi[0],(lo[1]<<10)|hi[1]


def load(allocate,rule,w,h,p,s):
    import numpy as np
    packed=read_program(rule,w,p,s,height=h,seam=True)
    if packed is None:
        packed=layered.program(*layered.schedule(rule,w,h,p,s,tagged=True))
    code,edges=packed
    words=np.frombuffer(code,dtype=np.uint64)
    pairs=words[edges:]
    pairs=pairs[(pairs & np.uint64(layered.PAD))==0]
    tags=(((pairs>>15)&1023)<<10 | (pairs>>47)&1023).astype("u4")
    swap=(tags>>10)|((tags&1023)<<10)
    order=np.argsort(swap,kind="stable")
    alternate=swap[order]
    joins=len(code)-edges
    buf=allocate(shape=(len(code)+16+joins+16,),dtype="u8")
    try:
        if buf.device_address%128 or buf.device_address+buf.nbytes>1<<32:
            raise RuntimeError("unaligned or unaddressable seam buffer")
        buf[:]=layered.PAD
        buf[:len(code)]=words
        offset=len(code)+16
        buf[offset:offset+len(pairs)]=pairs[order]
        buf.flush()
        index=_Index(buf.device_address,edges,joins,buf.device_address+offset*8,len(tags),
                     ((1<<w)-1)*1025,h,(P*2)(tags.ctypes.data_as(P),alternate.ctypes.data_as(P)))
        # ctypes pointer fields alone do not own NumPy array storage.
        return buf,index,(tags,alternate)
    except BaseException:
        buf.freebuffer()
        raise


@contextmanager
def session(rule,width,height,period=1,statorless=False,bitfile=BITFILE):
    import numpy as np
    import threading
    from pynq import allocate
    validate(width,height,period,statorless)
    w,h=sorted((width,height))
    lib=C.CDLL(str(Path(__file__).with_name("libtransfer_mmio.so")))
    invoke=lib.seam_run
    invoke.argtypes=[C.c_void_p,C.POINTER(_Index),P,U,U,C.POINTER(C.c_uint64),P]
    invoke.restype=C.c_int
    with hardware(bitfile,0x52545733) as (regs,overlay):
        plans=[]
        cached=None
        active=True
        lock=threading.RLock()
        try:
            for phases in ([2,1] if period==2 and not statorless else [period]):
                plans.append(load(allocate,rule,w,h,phases,statorless))
            descriptors=[_Submit(regs.array.ctypes.data,C.pointer(idx),1,len(plans)==1) for _,idx,_ in plans]
            def run(masks):
                nonlocal cached
                with lock:
                    if not active:raise RuntimeError("seam session closed")
                    values=np.ascontiguousarray(masks)
                    if values.dtype==np.dtype("u4") and hasattr(_mmio,"run_seam"):
                        result=elapsed=None
                        for i,desc in enumerate(descriptors):
                            desc.cold=int(cached!=i)
                            cached=None
                            raw,ticks=_mmio.run_seam(desc,values)
                            cached=i
                            a=np.frombuffer(raw,dtype="u8");c=np.frombuffer(ticks,dtype="u4")
                            if i:
                                result-=a;elapsed+=c
                            else:
                                result=a;elapsed=c
                        return result,elapsed
                    if (values.ndim!=2 or values.shape[1]!=2 or len(values)==0 or
                            values.dtype.kind not in "ui" or values.min()<0 or values.max()>0xfffff):
                        raise ValueError("expected an array of nonnegative integer [on,off] row masks")
                    values=values.astype("u4",copy=False)
                    result=np.zeros(len(values),dtype="u8")
                    elapsed=np.zeros(len(values),dtype="u4")
                    raw=np.empty_like(result);cycles=np.empty_like(elapsed)
                    for i,(_,index,_) in enumerate(plans):
                        rc=invoke(regs.array.ctypes.data,C.byref(index),values.ctypes.data_as(P),
                            len(values),int(cached!=i),raw.ctypes.data_as(C.POINTER(C.c_uint64)),
                            cycles.ctypes.data_as(P))
                        if rc:
                            cached=None
                            if rc==-4:raise ValueError("invalid midpoint masks")
                            raise IOError("seam MMIO failure {}".format(rc))
                        cached=i
                        if i:result-=raw
                        else:result[:]=raw
                        elapsed+=cycles
                    if len(plans)==1:result-=(values[:,0]==0)
                    return result,elapsed
            yield run
        finally:
            with lock:
                active=False
                if regs.read(4)&1:overlay.download()
                for buf,_,_ in plans:buf.freebuffer()
