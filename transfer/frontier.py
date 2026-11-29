"""Stream bounded oscillator witnesses from the programmable temporal DFS core."""
from contextlib import contextmanager
import ctypes as C
from functools import lru_cache
from pathlib import Path
import threading

from transfer.rules import truth
from transfer.search import hardware,_mmio

BITFILE=Path(__file__).with_name("output")/"frontier.bit"
FARM_BITFILE=BITFILE.with_name("frontier8.bit")
ORBIT_BITFILE=BITFILE.with_name("orbit4.bit")
rule_bytes=lru_cache(maxsize=32)(truth)

class _Descriptor(C.Structure):
    _fields_=[("reg",C.c_void_p)]+[(k,C.c_uint32) for k in
              ("mode","w","h","period","statorless")]+[("on",C.c_uint64),("off",C.c_uint64)]


@lru_cache(maxsize=32)
def rule_words(rule):
    table=rule_bytes(rule)
    if table[0]:raise ValueError("a vacuum exterior requires a non-B0 rule")
    return tuple(sum(table[32*i+j]<<j for j in range(32)) for i in range(16))


def masks(spec,w,h):
    result=[]
    for key in ("on","off"):
        bits=0
        cells=spec.get(key,[])
        if not isinstance(cells,(list,tuple)):raise ValueError("expected a list of pinned coordinates")
        for cell in cells:
            if (not isinstance(cell,(list,tuple)) or len(cell)!=2 or any(type(v)!=int for v in cell)
                    or not 0<=cell[0]<w or not 0<=cell[1]<h):
                raise ValueError("invalid pinned coordinate")
            bits|=1<<(8*cell[1]+cell[0])
        result.append(bits)
    if result[0]&result[1]:raise ValueError("conflicting pins")
    return tuple(result)


def replay(seed,w,h,p,statorless,table,on,off):
    if not seed or seed&on!=on or seed&off:raise RuntimeError("witness violates initial template")
    rows=[(seed>>(8*y))&255 for y in range(h)]
    if seed>>(8*h) or any(row>>w for row in rows):raise RuntimeError("out-of-bounds seed")
    initial={(x,y) for y,row in enumerate(rows) for x in range(w) if row>>x&1}
    state=initial
    common=set(initial)
    for t in range(1,p+1):
        coords={(x+dx,y+dy) for x,y in state for dy in (-1,0,1) for dx in (-1,0,1)}
        state={(x,y) for x,y in coords if table[sum(((x+dx,y+dy) in state)<<(4+dx+3*dy)
                                                 for dy in (-1,0,1) for dx in (-1,0,1))]}
        if (state==initial)!=(t==p) or any(not(0<=x<w and 0<=y<h) for x,y in state):
            raise RuntimeError("witness failed primitive-period or exterior check")
        common.intersection_update(state)
    if statorless and common:raise RuntimeError("witness has a stator")
    return rows,len(initial)


@contextmanager
def session(bitfile=BITFILE):
    lib=C.CDLL(str(Path(__file__).with_name("libtransfer_mmio.so")))
    step=lib.frontier_step
    u32,u64=C.c_uint32,C.c_uint64
    step.argtypes=[C.c_void_p,u32,u32,u64,u64,C.POINTER(u64),C.POINTER(u32)]
    step.restype=C.c_int
    verify=lib.frontier_verify
    verify.argtypes=[C.c_char_p,u32,u32,u32,u32,u64,u64,u64]
    verify.restype=C.c_int
    engines={0x46524e31:"pl-frontier",0x46524e38:"pl-frontier8",0x4f524234:"pl-orbit4"}
    with hardware(bitfile,tuple(engines)) as (reg,overlay):
        address=reg.array.ctypes.data
        engine=engines[reg.read(0)]
        native=getattr(_mmio,"frontier_next",None)
        native_first=getattr(_mmio,"frontier_first",None)
        active=True
        running=False
        loaded=None
        lock=threading.Lock()
        def describe(spec):
            if not isinstance(spec,dict) or set(spec)-{"rule","width","height","period","statorless","on","off",
                                                       "limit","count_only","max_cycles"}:
                raise ValueError("unsupported frontier query fields")
            w,h=spec.get("width"),spec.get("height")
            p,s=spec.get("period",1),spec.get("statorless",False)
            limit,cap=spec.get("limit",0),spec.get("max_cycles",0)
            count_only=spec.get("count_only",False)
            if (any(type(v)!=int for v in (w,h,p,limit,cap)) or not 1<=w<=8 or not 1<=h<=8 or
                    not 1<=p<=4 or type(s)!=bool or (s and p==1) or min(limit,cap)<0 or
                    type(count_only)!=bool or (count_only and limit)):
                raise ValueError("expected box sides 1..8, period 1..4 and compatible search limits")
            if engine=="pl-orbit4" and max(w,h)>4:
                raise ValueError("pl-orbit4 supports box sides 1..4")
            rule=spec.get("rule","B3/S23")
            words=rule_words(rule)
            on,off=masks(spec,w,h)
            mode=w|(h<<4)|(p<<8)|(int(s)<<11)
            phases=rule_bytes(rule)
            desc=_Descriptor(address,mode,w,h,p,s,on,off)
            return desc,words,on,off,mode,phases,w,h,p,s,rule,count_only,limit,cap

        def prepare(spec):
            args=describe(spec)
            return lambda:execute(*args)

        def load_rule(words):
            nonlocal loaded
            if loaded!=words:
                for i,word in enumerate(words):reg.write(64+4*i,word)
                loaded=words

        def prepare_first(spec):
            """Return a callable producing (verified packed seed or None, active cycles)."""
            args=describe(spec)
            desc,words,on,off,mode,phases,w,h,p,s,rule,count_only,limit,cap=args
            if count_only or limit>1 or cap:
                raise ValueError("prepare_first searches to the first witness or exhaustion without a cycle cap")
            if not native:
                def first():
                    result=list(execute(*args[:-2],1,0))
                    seed=sum(v<<(8*y) for y,v in enumerate(result[0]["rows"])) if len(result)>1 else None
                    return seed,result[-1]["active_cycles"]
                return first
            def first():
                with lock:
                    if not active or running:raise RuntimeError("frontier session closed or occupied")
                    load_rule(words)
                    if native_first:
                        return native_first(desc,phases)
                    resume=False
                    total=0
                    while True:
                        status,seed,ticks=native(desc,phases,resume,1000000)
                        total+=ticks
                        if status<2:return (seed if status else None),total
                        if status!=2:raise IOError("unexpected frontier status")
                        resume=True
            return first

        def execute(desc,words,on,off,mode,phases,w,h,p,s,rule,count_only,limit,cap):
            nonlocal running
            seed=u64();ticks=u32()
            hits=cycles=0
            with lock:
                if not active or running:raise RuntimeError("frontier session closed or occupied")
                running=True
            try:
                with lock:
                    if not active:raise RuntimeError("closed frontier session")
                    load_rule(words)
                while True:
                    budget=min(1000000,cap-cycles) if cap else 1000000
                    if not budget:reason="max_cycles";break
                    with lock:
                        if not active:raise RuntimeError("closed frontier session")
                        if native:
                            status,value,elapsed=native(desc,phases,bool(mode&65536),budget)
                        else:
                            status=step(address,mode,budget,on,off,C.byref(seed),C.byref(ticks))
                            value,elapsed=seed.value,ticks.value
                    if status not in (0,1,2):raise IOError("frontier submission failed ({})".format(status))
                    cycles+=elapsed
                    mode|=65536
                    if status==0:reason="complete";break
                    if status==2:continue
                    hits+=1
                    if not count_only:
                        if not native and verify(phases,w,h,p,s,on,off,value):
                            raise RuntimeError("frontier witness failed forward replay")
                        rows=[(value>>(8*y))&255 for y in range(h)]
                        pop=bin(value).count("1")
                        yield dict(type="match",rule=rule,width=w,height=h,tested_period=p,rows=rows,population=pop)
                    if limit and hits==limit:reason="limit";break
                yield dict(type="summary",engine=engine,rule=rule,solutions=hits,
                           exhaustive=reason=="complete",stop=reason,active_cycles=cycles)
            finally:
                with lock:running=False
        def search(spec):return prepare(spec)()
        search.prepare=prepare
        search.prepare_first=prepare_first
        try:yield search
        finally:
            with lock:
                active=False
                if reg.read(4)&1:overlay.download()


def search(spec,bitfile=BITFILE):
    with session(bitfile) as run:yield from run(spec)
