"""Find the least matching nonempty 4x4-stride seed for each phase-zero template."""
import argparse
from contextlib import contextmanager
import ctypes as C
import json
from pathlib import Path
import threading
from time import perf_counter

import numpy as np

from exact.query import expand_initial
from transfer.frontier import masks,rule_bytes,rule_words
from transfer.search import hardware,_mmio

BITFILE=Path(__file__).with_name("output")/"witness_index.bit"
FILTER_BITFILE=BITFILE.with_name("witness_filter.bit")
DMA_BITFILE=BITFILE.with_name("witness_dma.bit")
U=C.c_uint32
PU=C.POINTER(U)
PH=C.POINTER(C.c_uint16)

class _Dma(C.Structure):
    _fields_=[("data",C.c_void_p),("handle",C.c_void_p),("address",U),("bo",U),("sync",C.c_void_p)]


class _Buffers(C.Structure):
    _fields_=[("reg",C.c_void_p),("mode",U),("count",U),("pins",PU),("seeds",PH),
              ("cycles",U),("dma",C.POINTER(_Dma))]


def pack(spec,w,h):
    if not isinstance(spec,dict) or set(spec)-{"on","off","initial"}:
        raise ValueError("a template contains initial rows or on/off coordinates")
    on,off=masks(expand_initial(dict(spec,width=w,height=h)),w,h)
    def compact(bits):
        return sum(((bits>>(8*y))&15)<<(4*y) for y in range(h))
    return compact(on)|(compact(off)<<16)


def rows(seed,height):
    return [(int(seed)>>(4*y))&15 for y in range(height)] if seed else None


def inputs(pins):
    values=np.asarray(pins)
    if values.ndim!=1 or not 1<=len(values)<=128 or values.dtype.kind not in "iu":
        raise ValueError("expected 1..128 packed integer masks")
    if values.dtype!=np.dtype("uint32") and (values.min()<0 or values.max()>0xffffffff):
        raise ValueError("pins must fit in uint32")
    return np.ascontiguousarray(values,dtype=np.uint32)


@contextmanager
def session(rule,width,height,period=1,statorless=False,*,library=None,bitfile=None,transport="auto"):
    if (any(type(i)!=int or not 1<=i<=4 for i in (width,height,period)) or
            type(statorless)!=bool or (period==1 and statorless)):
        raise ValueError("expected sides and primitive period in 1..4; statorless requires period >=2")
    if transport not in ("auto","mmio","dma","dma-sync") or (library is not None and transport!="auto"):
        raise ValueError("transport selects auto, mmio, dma, or dma-sync on the PL")
    words=rule_words(rule)
    mode=width|(height<<4)|(period<<8)|(int(statorless)<<11)
    lock=threading.Lock()
    active=True
    fast=None
    dma_ptr=None
    def use_dma(count):
        return dma_ptr if transport.startswith("dma") or count>=48 else None
    def buffers(count):
        """Allocate owned input/output arrays once. Replace pins before each launch."""
        if type(count)!=int or not 1<=count<=128:raise ValueError("batch size must be 1..128")
        pins=np.zeros(count,dtype=np.uint32)
        seeds=np.zeros(count,dtype=np.uint16)
        ins,outs=pins.ctypes.data_as(PU),seeds.ctypes.data_as(PH)
        direct=getattr(_mmio,"run_index_buffers_v2",None) if library is None else None
        desc=_Buffers(address,mode,count,ins,outs,0,use_dma(count)) if library is None else None
        def launch(raw=None):
            with lock:
                if not active:raise RuntimeError("witness index is closed")
                if raw is not None and fast:
                    fast(desc,raw)
                    return seeds
                if raw is None and direct:
                    direct(desc)
                    return seeds
                src=ins
                if raw is not None:
                    source=inputs(raw)
                    if len(source)!=count:raise ValueError("wrong prepared batch length")
                    src=source.ctypes.data_as(PU)
                rc=work(src,count,outs)
                if rc==-4:raise ValueError("overlapping or out-of-bounds pins")
                if rc:raise IOError("witness lookup failed ({})".format(rc))
                return seeds
        if desc is not None:
            def profile():
                with lock:
                    if not active:raise RuntimeError("witness index is closed")
                    stamps=(C.c_uint64*4)()
                    rc=lib.witness_batch_submit(C.byref(desc),stamps)
                    if rc:raise IOError("profiling submission failed ({})".format(rc))
                    return tuple((stamps[i+1]-stamps[i])/1000 for i in range(3))+(desc.cycles,)
            launch.profile=profile
        return pins,launch
    def submit(raw):
        with lock:
            if not active:raise RuntimeError("witness index is closed")
            if fast:
                pins=raw if isinstance(raw,np.ndarray) and raw.dtype==np.uint32 and raw.flags.c_contiguous else inputs(raw)
                desc=dma_submit if use_dma(len(pins)) else mmio_submit
                return np.frombuffer(fast(desc,pins),dtype=np.uint16)
            pins=inputs(raw)
            out=np.empty(len(pins),dtype=np.uint16)
            status=work(pins.ctypes.data_as(PU),len(pins),out.ctypes.data_as(PH))
            if status==-4:raise ValueError("overlapping pins or pins outside the rectangle")
            if status:raise IOError("witness lookup failed ({})".format(status))
            return out
    submit.buffers=buffers
    if library is not None:
        lib=C.CDLL(str(Path(library).resolve()))
        lib.index_open.argtypes=[C.c_char_p,U,U,U,U];lib.index_open.restype=C.c_void_p
        lib.index_free.argtypes=[C.c_void_p];lib.index_free.restype=None
        lib.index_query.argtypes=[C.c_void_p,PU,U,PH];lib.index_query.restype=C.c_int
        begin=perf_counter()
        plan=lib.index_open(rule_bytes(rule),width,height,period,statorless)
        submit.build_s=perf_counter()-begin
        if not plan:raise RuntimeError("desktop index construction failed")
        def work(p,n,out):return lib.index_query(plan,p,n,out)
        try:yield submit
        finally:
            with lock:
                active=False;lib.index_free(plan)
    else:
        if bitfile is None:
            bitfile=BITFILE
            if DMA_BITFILE.is_file() and DMA_BITFILE.with_suffix(".hwh").is_file():
                bitfile=DMA_BITFILE
            elif width==4 and height==4 and FILTER_BITFILE.is_file() and FILTER_BITFILE.with_suffix(".hwh").is_file():
                bitfile=FILTER_BITFILE
        lib=C.CDLL(str(Path(__file__).with_name("libtransfer_mmio.so")))
        lib.witness_batch_submit.argtypes=[C.POINTER(_Buffers),C.POINTER(C.c_uint64)]
        lib.witness_batch_submit.restype=C.c_int
        lib.witness_index_submit.argtypes=[C.c_void_p,U,PU,U,PH,PU]
        lib.witness_index_submit.restype=C.c_int
        with hardware(bitfile,0x57495831) as (reg,overlay):
            ticks=U()
            address=reg.array.ctypes.data
            fast=getattr(_mmio,"run_index_array_v2",None)
            dma_buffer=None
            def work(p,n,out):
                if n and use_dma(n):
                    desc=_Buffers(address,mode,n,p,out,0,dma_ptr)
                    return lib.witness_batch_submit(C.byref(desc),None)
                return lib.witness_index_submit(address,mode,p,n,out,C.byref(ticks))
            try:
                dma_capable=bool(reg.read(56)&1)
                if transport.startswith("dma") and not dma_capable:raise ValueError("bitstream does not support DMA")
                if dma_capable and transport!="mmio":
                    from pynq import allocate
                    from pynq._3rdparty import xrt
                    from pynq.pl_server.xrt_device import XrtMemory
                    dma_buffer=allocate(shape=(768,),dtype=np.uint8,cacheable=0)
                    addr=int(dma_buffer.device_address)
                    if addr&4095 or addr>0xffffffff:raise ValueError("expected a page-aligned 32-bit DMA address")
                    dma_buffer.flush()
                    # ZOCL makes non-cacheable CMA allocations coherent. Only
                    # use that contract for the embedded XRT allocator/driver.
                    driver=Path("/sys/class/drm/renderD128/device/driver")
                    coherent=(isinstance(getattr(dma_buffer,"memory",None),XrtMemory) and
                              driver.resolve().name=="zocl-drm" and transport!="dma-sync")
                    sync=None if coherent else C.cast(xrt.libc.xclSyncBO,C.c_void_p)
                    dma_desc=_Dma(dma_buffer.ctypes.data,C.cast(dma_buffer.device.handle,C.c_void_p),addr,dma_buffer.bo,sync)
                    dma_ptr=C.pointer(dma_desc)
                mmio_submit=_Buffers(address,mode,0,None,None,0,None)
                dma_submit=_Buffers(address,mode,0,None,None,0,dma_ptr)
                begin=perf_counter()
                for i,word in enumerate(words):reg.write(64+4*i,word)
                if work(None,0,None):raise IOError("PL witness index construction failed")
                submit.build_s=perf_counter()-begin
                submit.build_cycles=ticks.value
                def read_cycles():
                    with lock:
                        if not active:raise RuntimeError("witness index is closed")
                        return reg.read(32)
                submit.read_cycles=read_cycles
                yield submit
            finally:
                with lock:
                    active=False
                    if reg.read(4)&1:overlay.download()
                    if dma_buffer is not None:dma_buffer.freebuffer()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("query",type=Path)
    ap.add_argument("--library",type=Path,help="CPU or CUDA library; defaults to the PL")
    ap.add_argument("--bitfile",type=Path,help="Override automatic PL index selection")
    ap.add_argument("--transport",choices=("auto","dma","dma-sync","mmio"),default="auto")
    args=ap.parse_args()
    q=json.loads(args.query.read_text())
    if not isinstance(q,dict) or set(q)-{"rule","width","height","period","statorless","templates"}:
        ap.error("expected a single rule, box, period, stator condition and a template list")
    if not isinstance(q.get("templates"),list) or not all(key in q for key in ("rule","width","height")):
        ap.error("expected rule, width, height and a list of templates")
    templates=q.pop("templates")
    w,h=q["width"],q["height"]
    with session(**q,library=args.library,bitfile=args.bitfile,transport=args.transport) as run:
        for begin in range(0,len(templates),128):
            witnesses=run([pack(m,w,h) for m in templates[begin:begin+128]])
            for i,seed in enumerate(witnesses,begin):
                print(json.dumps(dict(template=i,rows=rows(seed,h))))


if __name__=="__main__":main()
