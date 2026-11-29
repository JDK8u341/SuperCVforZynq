"""Exact counts with changing phase-zero constraints on the two midpoint rows."""
from contextlib import contextmanager
import ctypes as C
from pathlib import Path
import threading

import numpy as np

from transfer import layered
from transfer.pack import read_program
from transfer.search import hardware,validate,_mmio

OUTPUT=Path(__file__).with_name("output")
U=C.c_uint32
P=C.POINTER(U)
W=C.POINTER(C.c_uint64)
MASK_DTYPE=np.dtype("u4")
COUNT_DTYPE=np.dtype("u8")

class _Batch(C.Structure):
    _fields_=[("reg",C.c_void_p),("address",U),("row_mask",U)]


def phase_table(rule,w,h,p,s):
    packed=read_program(rule,w,p,s,height=h,seam=True)
    if packed is None:
        packed=layered.program(*layered.schedule(rule,w,h,p,s,tagged=True))
    code,edges=packed
    words=np.frombuffer(code,dtype=np.uint64)
    end=np.flatnonzero(words[:edges] & np.uint64(layered.END_LAYER))+1
    if len(end)!=(h+3)//2 or end[-1]!=edges:
        raise ValueError("incorrect layer boundaries")
    current=np.ones(1,dtype="u8")
    begin=0
    for stop in end:
        layer=words[begin:stop]
        active=layer[(layer&np.uint64(layered.PAD))==0]
        # A missing second arc carries weight zero and a valid column zero.
        if len(active):
            weight=current[active&32767]*((active>>15)&2047)
            weight+=current[(active>>32)&32767]*((active>>47)&2047)
            ends=np.flatnonzero(active>>63)
            if not len(ends) or ends[-1]!=len(active)-1:raise ValueError("unterminated row")
            following=np.add.reduceat(weight,np.r_[0,ends[:-1]+1])
        else:
            following=np.empty(0,dtype="u8")
        previous,current=current,following
        begin=stop
    pairs=words[edges:]
    pairs=pairs[(pairs&np.uint64(layered.PAD))==0]
    upper=(pairs>>15)&255
    lower=(pairs>>47)&255
    # Address order puts one bit from each row in the two low bits (four banks).
    addresses=(upper>>1)<<9 | (lower>>1)<<2 | (upper&1)<<1 | (lower&1)
    values=np.zeros(65536,dtype="u8")
    np.add.at(values,addresses,current[pairs&32767]*(previous if h%2 else current)[(pairs>>32)&32767])
    return values


def table(rule,width,height,period=1,statorless=False):
    validate(width,height,period,statorless)
    w,h=sorted((width,height))
    values=phase_table(rule,w,h,period,statorless)
    if period==2 and not statorless:values-=phase_table(rule,w,h,1,False)
    else:values[0]-=np.uint64(1)
    return values


def validate_masks(masks):
    values=np.asarray(masks)
    if values.ndim!=2 or values.shape[1]!=2 or not 1<=len(values)<=128 or values.dtype.kind not in "ui":
        raise ValueError("expected 1..128 pairs of unsigned midpoint masks")
    if values.dtype!=np.dtype("u4"):
        if values.min()<0 or values.max()>0xfffff:raise ValueError("invalid midpoint mask")
    return np.ascontiguousarray(values,dtype="u4")


@contextmanager
def session(rule,width,height,period=1,statorless=False,*,bitfile=None):
    from pynq import allocate
    if bitfile is None:
        bitfile=OUTPUT/"marginal_111.bit"
        if not bitfile.is_file() or not bitfile.with_suffix(".hwh").is_file():bitfile=OUTPUT/"marginal.bit"
    values=table(rule,width,height,period,statorless)
    row_mask=(1<<min(width,height))-1
    library=C.CDLL(str(Path(__file__).with_name("libtransfer_mmio.so")))
    submit=library.marginal_submit
    submit.argtypes=[C.c_void_p,U,P,U,U,W,P]
    submit.restype=C.c_int
    with hardware(bitfile,(0x4d415231,0x4d415232)) as (regs,overlay):
        direct=regs.read(0)==0x4d415232
        buf=allocate(shape=(65536,),dtype="u8")
        lock=threading.RLock()
        active=True
        try:
            if buf.device_address%128 or buf.device_address+buf.nbytes>1<<32:
                raise RuntimeError("invalid marginal DMA buffer")
            buf[:]=values
            buf.flush()
            ticks=U()
            if submit(regs.array.ctypes.data,buf.device_address,None,0,row_mask,None,C.byref(ticks)):
                raise IOError("marginal BRAM load failed")
            dma=buf[:128]
            flush=dma.flush
            desc=_Batch(regs.array.ctypes.data,buf.device_address,row_mask|(512 if direct else 0))
            native=getattr(_mmio,"run_marginal",None)
            def run(masks):
                with lock:
                    if not active:raise RuntimeError("closed marginal session")
                    if native:
                        if isinstance(masks,np.ndarray) and masks.dtype==MASK_DTYPE and masks.flags.c_contiguous:
                            queries=masks  # Native buffer validation also checks both dimensions.
                        else:queries=validate_masks(masks)
                        raw,clocks=native(desc,queries,dma,flush)
                        return np.frombuffer(raw,dtype=COUNT_DTYPE),clocks
                    queries=validate_masks(masks)
                    output=np.empty(len(queries),dtype="u8")
                    inline=direct and len(queries)==1
                    if not inline:
                        view=dma[:len(queries)]
                        view.view("u4")[:]=queries.reshape(-1)
                        view.flush()
                    rc=submit(regs.array.ctypes.data,buf.device_address,queries.ctypes.data_as(P),
                              len(queries),row_mask|(512 if inline else 0),output.ctypes.data_as(W),C.byref(ticks))
                    if rc==-4:raise ValueError("invalid midpoint mask")
                    if rc:raise IOError("marginal batch failed ({})".format(rc))
                    return output,int(ticks.value)
            yield run
        finally:
            with lock:
                active=False
                if regs.read(4)&1:overlay.download()
                buf.freebuffer()
