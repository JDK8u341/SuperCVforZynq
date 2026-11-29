"""Exact census and minimum witness for bounded oscillators and unit-displacement spaceships."""
import argparse
from functools import lru_cache
from contextlib import contextmanager,ExitStack
import ctypes as C
import json
from pathlib import Path
import threading

from exact.query import expand_initial
from transfer.frontier import masks,rule_bytes,rule_words
from transfer.search import hardware,_mmio

BITFILE=Path(__file__).with_name("output")/"orbit_pipe.bit"
U,W=C.c_uint32,C.c_uint64
CHUNK=1<<24

class _Pair(C.Structure):
    _fields_=[("count",W),("minimum",W)]

class _Descriptor(C.Structure):
    _fields_=[("reg",C.c_void_p),("mode",U),("on",W),("off",W)]


@lru_cache(maxsize=512)
def _initial_row(row):
    if len(row)>8 or set(row)-{"#",".","?"}:raise ValueError("invalid orbit template row")
    return (sum(1<<x for x,c in enumerate(row) if c=="#"),
            sum(1<<x for x,c in enumerate(row) if c=="."))

@lru_cache(maxsize=256)
def _initial_masks(width,rows):
    on=off=0
    for y,row in enumerate(rows):
        if not isinstance(row,str) or len(row)!=width:raise ValueError("initial width mismatch")
        live,dead=_initial_row(row)
        on|=live<<(8*y);off|=dead<<(8*y)
    return on,off


def encode(spec):
    if not isinstance(spec,dict):raise ValueError("expected a query object")
    q=spec
    if set(q)-{"initial","width","height","period","rule","displacement","statorless","on","off"}:
        raise ValueError("unknown orbit query constraint")
    rows=q.get("initial")
    if "initial" in q and (not isinstance(rows,list) or not rows or not isinstance(rows[0],str)):
        raise ValueError("initial must contain rows of '#', '.', '?'")
    w,h,p=q.get("width",len(rows[0]) if rows else None),q.get("height",len(rows) if rows else None),q.get("period",1)
    d=q.get("displacement",[0,0]);s=q.get("statorless",False)
    if (any(type(v)!=int for v in (w,h,p)) or not 1<=w<=8 or not 1<=h<=8 or not 1<=p<=6 or
            not isinstance(d,(tuple,list)) or len(d)!=2 or any(type(v)!=int or abs(v)>1 for v in d) or
            type(s)!=bool or s and (p==1 or any(d))):
        raise ValueError("expected sides 1..8, period 1..6, displacement components -1..1; statorless requires stationary P2..6")
    on,off=masks(q,w,h) if "on" in q or "off" in q else (0,0)
    if rows:
        if len(rows)!=h:raise ValueError("initial height mismatch")
        if not all(isinstance(row,str) for row in rows):raise ValueError("invalid initial row")
        live,dead=_initial_masks(w,tuple(rows))
        on|=live;off|=dead
        if on&off:raise ValueError("conflicting pinned cells")
    mode=w|(h<<4)|(p<<8)|(s<<11)|((d[0]%3)<<12)|((d[1]%3)<<14)
    return q.get("rule","B3/S23"),mode,on,off,1<<(w*h-bin(on|off).count("1"))


@contextmanager
def session(*,bitfile=BITFILE,library=None,workers=1):
    """Prepare a template once, then repeat the exact computation on demand."""
    if type(workers)!=int or not 1<=workers<=64:raise ValueError("workers must be 1..64")
    lock=threading.Lock()
    with ExitStack() as stack:
        loaded=None
        handles={}
        closed=False
        if library is None:
            if workers!=1:raise ValueError("workers selects CPU workers")
            reg,overlay=stack.enter_context(hardware(bitfile,0x4f504936))
            address=reg.array.ctypes.data
            lib=C.CDLL(str(Path(__file__).with_name("libtransfer_mmio.so")))
            work=lib.orbit_pipe_range
            work.argtypes=[C.c_void_p,U,U,W,W,C.POINTER(W),C.POINTER(W),C.POINTER(U)]
            work.restype=C.c_int
            native=getattr(_mmio,"orbit_range",None)
        else:
            lib=C.CDLL(str(Path(library).resolve()))
            lib.pipe_open.argtypes=[C.c_char_p];lib.pipe_open.restype=C.c_void_p
            lib.pipe_free.argtypes=[C.c_void_p];lib.pipe_free.restype=None
            lib.pipe_range.argtypes=[C.c_void_p,U,W,W,W,U,U,C.POINTER(_Pair)]
            lib.pipe_range.restype=C.c_int

        def prepare(spec):
            rule,mode,on,off,domain=encode(spec)
            words=rule_words(rule)
            desc=_Descriptor(address,mode,on,off) if library is None else None
            with lock:
                if closed:raise RuntimeError("orbit session is closed")
                if library is not None and rule not in handles:
                    handle=lib.pipe_open(rule_bytes(rule))
                    if not handle:raise RuntimeError("desktop orbit initialization failed")
                    handles[rule]=handle
                    stack.callback(lib.pipe_free,handle)

            def run(max_candidates=None,chunk_size=CHUNK):
                nonlocal loaded
                if max_candidates is not None and (type(max_candidates)!=int or max_candidates<1):
                    raise ValueError("max_candidates must be positive")
                if type(chunk_size)!=int or not 1<=chunk_size<=CHUNK:raise ValueError("invalid scan chunk size")
                stop=domain if max_candidates is None else min(domain,max_candidates)
                count=minimum=cycles=0
                with lock:
                    if closed:raise RuntimeError("orbit session is closed")
                    if library is None and loaded!=rule:
                        for i,word in enumerate(words):reg.write(64+4*i,word)
                        loaded=rule
                    for first in range(0,stop,chunk_size):
                        n=min(chunk_size,stop-first)
                        if library is None:
                            if native:
                                rc,minimum,count,ticks=native(desc,n,bool(first))
                            else:
                                m,c,clocks=W(),W(),U()
                                rc=work(address,mode|(65536 if first else 0),n,on,off,
                                        C.byref(m),C.byref(c),C.byref(clocks))
                                count,minimum,ticks=c.value,m.value,clocks.value
                            if rc!=(0 if first+n==domain else 2):
                                raise RuntimeError("PL scan status disagrees with candidate range ({})".format(rc))
                            cycles+=ticks
                        else:
                            pair=_Pair()
                            if lib.pipe_range(handles[rule],mode,on,off,first,n,workers,C.byref(pair)):
                                raise RuntimeError("desktop orbit scan failed")
                            count+=pair.count
                            if pair.count and not minimum:minimum=pair.minimum
                return dict(count=count,minimum=minimum or None,candidates=stop,exhaustive=stop==domain,
                            cycles=cycles if library is None else None)
            return run
        try:yield prepare
        finally:
            with lock:
                closed=True
                if library is None and reg.read(4)&1:overlay.download()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query",type=Path)
    parser.add_argument("--library",type=Path)
    parser.add_argument("--bitfile",type=Path)
    parser.add_argument("--workers",type=int,default=1)
    parser.add_argument("--max-candidates",type=int)
    engines=parser.add_mutually_exclusive_group()
    engines.add_argument("--factor",action="store_true",help="Factor independent light cones, including templates wider than eight cells")
    engines.add_argument("--split",action="store_true",help="Project stationary P1/P2 domains with up to 20 unknown cells")
    engines.add_argument("--ternary",action="store_true",help="Propagate forced live/dead cells in both split domains")
    args=parser.parse_args()
    spec=json.loads(args.query.read_text())
    open_session=session
    default_bitfile=BITFILE
    if args.ternary or args.split:
        from transfer.orbit_split import session as open_session,BITFILE as default_bitfile
        if args.ternary:
            from transfer.orbit_split import TERNARY_BITFILE as default_bitfile
        if args.max_candidates is not None:parser.error("split searches perform a complete census")
    elif args.factor:
        from transfer.orbit_factors import session as open_session
        if args.max_candidates is not None:parser.error("--factor performs complete local scans")
    with open_session(bitfile=args.bitfile or default_bitfile,library=args.library,workers=args.workers,
                      **({"ternary":True} if args.ternary else {})) as prepare:
        run=prepare(spec)
        result=run() if args.factor or args.split or args.ternary else run(args.max_candidates)
        seed=result["minimum"]
        q=expand_initial(spec);stride=q["width"] if args.factor else 8
        result["rows"]=None if seed is None else [(seed>>(stride*y))&((1<<q["width"])-1) for y in range(q["height"])]
        print(json.dumps(result))


if __name__=="__main__":main()
