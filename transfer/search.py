"""Exact, bounded P1/P2 counting on the rule-programmable Zynq transfer overlay."""
from contextlib import contextmanager
import ctypes as C
from pathlib import Path
import threading
import time

from transfer.graph import compile_graph, program
from transfer import layered
from transfer.pack import cached_factor,read_program
try:
    from transfer import _mmio
except ImportError:
    _mmio=None

BITFILE = Path(__file__).resolve().parent / "output" / "transfer.bit"

class _Program(C.Structure):
    _fields_ = [(name,C.c_uint32) for name in ("address","edges","joins")]


class _Plan(C.Structure):
    _fields_ = [("reg",C.c_void_p),("height",C.c_uint32),("programs",C.c_uint32),
                ("code",_Program*2),("result",C.c_uint64),("cycles",C.c_uint32)]


def validate(width,height,period,statorless):
    if (type(width)!=int or type(height)!=int or min(width,height)<1 or width*height>64
            or type(period)!=int or period not in (1,2) or type(statorless)!=bool
            or (period==1 and statorless)):
        raise ValueError("expected area 1..64, period 1 or 2, statorless only at period 2")


class Session:
    def __init__(self, device, allocate, use_layers=False, factored=False):
        self.device = device
        self.allocate = allocate
        self.use_layers=use_layers
        self.factored=factored
        self.loaded = {}
        self.lock = threading.RLock()
        self.closed = False
        self.native = None
        library=Path(__file__).with_name("libtransfer_mmio.so")
        if library.is_file():
            self.native=C.CDLL(str(library)).transfer_submit
            self.native.argtypes=[C.POINTER(_Plan)]
            self.native.restype=C.c_int

    def load(self,rule,width,period,statorless,height,masks):
        plan_height=height if self.use_layers else 0
        key = rule,width,period,statorless,plan_height,masks
        if key not in self.loaded:
            packed=read_program(rule,width,period,statorless,height=plan_height,factored=self.factored,masks=masks)
            if packed is None and self.use_layers:
                layers,pairs=layered.schedule(rule,width,height,period,statorless,masks)
                if self.factored:
                    from transfer.factor import optimize
                    layers,pairs=optimize(layers,pairs,height)
                packed=layered.program(layers,pairs)
            if packed is None:
                graph = compile_graph(rule,width,period,statorless)
                if graph["colors"]>32768:
                    raise ValueError("transfer exceeds on-chip capacity of 32768 frontier counts")
                packed=program(graph)
            code,split=packed
            if len(code)>=1<<24:
                raise ValueError("transfer exceeds the instruction counter")
            buf = self.allocate(shape=(len(code),),dtype="u8")
            try:
                if buf.device_address%128 or buf.device_address+buf.nbytes > 1<<32:
                    raise RuntimeError("HP0 needs aligned 32-bit addressable memory")
                buf[:] = code
                buf.flush()
            except BaseException:
                buf.freebuffer()
                raise
            control=height
            if self.factored:
                import numpy as np
                depth=int(np.count_nonzero(np.frombuffer(code,dtype=np.uint64,count=split)&np.uint64(layered.END_LAYER)))
                control=2*depth-2-(height%2)
                if not 1<=control<=124:
                    buf.freebuffer()
                    raise ValueError("factored depth exceeds hardware sequencer")
            self.loaded[key] = buf,split,len(code)-split,control
        return self.loaded[key]

    def prepare(self,rule,width,height,period=1,statorless=False,*,masks=()):
        validate(width,height,period,statorless)
        if masks and (not self.use_layers or len(masks)!=height or any(
                type(a)!=int or type(b)!=int or min(a,b)<0 or (a|b)>=1<<width or a&b for a,b in masks)):
            raise ValueError("expected one disjoint pair of on/off row masks per row on the layered overlay")
        masks=tuple(map(tuple,masks))
        if not self.factored:return self._prepare(rule,width,height,period,statorless,masks)
        from transfer.factor import bisect_masks
        # A prebuilt pair of children is an exact cover even without compiling
        # the parent again. Each child file still goes through checksum checking.
        children=None
        if (not cached_factor(rule,width,height,period,statorless,masks).is_file()
                and any((a|b)!=(1<<width)-1 for a,b in (masks or [(0,0)]))):
            candidates=bisect_masks(width,height,masks)
            if all(cached_factor(rule,width,height,period,statorless,m).is_file() for m in candidates):
                children=candidates
        if children is None:
            try:
                return self._prepare(rule,width,height,period,statorless,masks)
            except layered.FrontierCapacityError:
                children=bisect_masks(width,height,masks)
        live,dead=children
        branches=[self.prepare(rule,width,height,period,statorless,masks=child) for child in (live,dead)]
        def run_branches():
            a,cycles_a=branches[0]()
            b,cycles_b=branches[1]()
            return a+b,cycles_a+cycles_b
        return run_branches

    def _prepare(self,rule,width,height,period,statorless,masks):
        # The native ABI subtracts one empty seed in a single-program query.
        # Requiring a live cell already excludes it from the graph.
        restore_empty=any(a for a,_ in masks) and (period==1 or statorless)
        with self.lock:
            if self.closed:
                raise RuntimeError("transfer session closed")
            programs = [self.load(rule,width,period,statorless,height,masks)]
            if period==2 and not statorless:
                programs.append(self.load(rule,width,1,False,height,masks))
            if self.native or _mmio:
                plan = _Plan(reg=self.device.array.ctypes.data,height=programs[0][3],programs=len(programs))
                for i,(buf,edges,joins,control) in enumerate(programs):
                    plan.code[i] = _Program(buf.device_address,edges,joins)
                # The legacy native ABI uses one control word for both phases.
                # Separate submissions preserve it with differently factored phases.
                separate=len({control for _,_,_,control in programs})>1
                if separate:
                    plans=[_Plan(reg=self.device.array.ctypes.data,height=control,programs=1)
                           for _,_,_,control in programs]
                    for i,item in enumerate(plans):item.code[0]=plan.code[i]
                pointer = C.pointer(plan)
                def submit():
                    with self.lock:
                        if self.closed:
                            raise RuntimeError("transfer session closed")
                        if separate:
                            raw=[]
                            cycles=0
                            for item in plans:
                                if _mmio:
                                    value,ticks=_mmio.run_row(item)
                                else:
                                    status=self.native(C.byref(item))
                                    if status:raise IOError("transfer MMIO failed with code {}".format(status))
                                    value,ticks=item.result,item.cycles
                                raw.append(value)
                                cycles+=ticks
                            return (raw[0]-(raw[1] if len(raw)==2 else 0))%(1<<64),cycles
                        if _mmio:
                            return _mmio.run_row(plan)
                        status=self.native(pointer)
                        if status:
                            raise IOError("transfer MMIO failed with code {}".format(status))
                        return plan.result,plan.cycles
                if not restore_empty:return submit
                def adjusted():
                    value,cycles=submit()
                    return (value+1)%(1<<64),cycles
                return adjusted
        def run():
            with self.lock:
                if self.closed:
                    raise RuntimeError("transfer session closed")
                counts = []
                cycles = 0
                for buf,edges,joins,control in programs:
                    regs = self.device
                    regs.write(8,buf.device_address)
                    regs.write(12,edges)
                    regs.write(16,joins)
                    regs.write(20,control)
                    regs.write(4,1)
                    deadline = time.monotonic()+5
                    while True:
                        status = regs.read(4)
                        if status & 2: break
                        if time.monotonic()>=deadline:
                            raise TimeoutError("HP0 transfer timed out")
                    if status & 4: raise IOError("HP0 AXI response or burst-length error")
                    counts.append(regs.read(24) | regs.read(28)<<32)
                    cycles += regs.read(32)
                # Counts wrap modulo 2^64. At most 2^64-1 nonempty labeled
                # seeds exist. Fixed states are exactly the nonprimitive P2 paths.
                return (counts[0]-(counts[1] if len(counts)==2 else int(not restore_empty))) % (1<<64),cycles
        return run


@contextmanager
def hardware(bitfile,identity):
    import fcntl
    import json
    from pynq import MMIO
    from life_search import _overlay
    path = Path(bitfile).resolve()
    with open("/tmp/pynq-life-search.lock","a+") as guard:
        fcntl.flock(guard,fcntl.LOCK_EX)
        revisions=path.stat().st_mtime_ns,path.with_suffix(".hwh").stat().st_mtime_ns
        overlay = _overlay(path,*revisions)
        # PYNQ may recognize a bitstream by path after its contents have been
        # replaced. Persist the pair's revision under the same board lock.
        stamp=json.dumps([str(path),*revisions])
        guard.seek(0)
        if guard.read()!=stamp or not overlay.is_loaded():
            overlay.download()
            guard.seek(0)
            guard.truncate()
            guard.write(stamp)
            guard.flush()
        ip = overlay.ip_dict["transfer_search_0"]
        device = MMIO(ip["phys_addr"],ip["addr_range"])
        valid_ids=identity if isinstance(identity,tuple) else (identity,)
        if device.read(0) not in valid_ids: raise RuntimeError("unexpected search overlay")
        yield device,overlay


@contextmanager
def session(bitfile=BITFILE,*,factored=False):
    from pynq import allocate
    with hardware(bitfile,(0x52545731,0x52545732)) as (device,overlay):
        use_layers=device.read(0)==0x52545732
        if factored and not use_layers:raise ValueError("factoring requires the layered overlay")
        active = Session(device,allocate,use_layers,factored)
        try:
            yield active
        finally:
            with active.lock:
                active.closed = True
                # On failure, quiesce the reader before releasing DMA memory.
                if device.read(4)&1: overlay.download()
                for buf,_,_,_ in active.loaded.values(): buf.freebuffer()


def count(spec,use_layers=False,factored=False):
    keys={"rule","width","height","period","statorless","count_only"}
    if use_layers:keys.update(("on","off"))
    if set(spec)-keys or spec.get("count_only") is not True:
        raise ValueError("unsupported field in transfer count: "+", ".join(sorted(set(spec)-keys)))
    rule = spec.get("rule","B3/S23")
    width,height = spec.get("width"),spec.get("height")
    period,statorless = spec.get("period",1),spec.get("statorless",False)
    validate(width,height,period,statorless)
    # Transposing the box preserves every isotropic rule and labeled count.
    masks=layered.fixed_rows(spec,width,height)
    with session(layered.bitfile() if use_layers else BITFILE,factored=factored) as engine:
        hits,cycles = engine.prepare(rule,min(width,height),max(width,height),period,statorless,masks=masks)()
    return dict(type="summary",engine="pl-factored" if factored else "pl-layered" if use_layers else "pl-row-transfer",rule=rule,solutions=hits,
                exhaustive=True,stop="complete",active_cycles=cycles)


def witnesses(rule,width,height,period,statorless,masks=()):
    from transfer.rules import truth
    short,long = sorted((width,height))
    graph = compile_graph(rule,short,period,statorless,keep_paths=True)
    adj,phases = graph["adjacency"],graph["phases"]
    nr = len(phases)
    table = truth(rule)
    # Distances from root in the reversed graph, via reflection of row pairs.
    order = [0]
    dist = {0:0}
    for k in order:
        for nxt in adj[k]:
            if nxt not in dist:
                dist[nxt] = dist[k]+1
                order.append(nxt)
    chosen=[]
    def visit(k,remaining):
        if not remaining:
            if not any(a for a,b in chosen) or (period==2 and all(a==b for a,b in chosen)):
                return
            rows = [a for a,b in chosen]
            if width!=short:
                rows = [sum(((r>>i)&1)<<j for j,r in enumerate(rows)) for i in range(height)]
            seed = {(x,y) for y,r in enumerate(rows) for x in range(width) if (r>>x)&1}
            state = seed
            for t in range(1,period+1):
                candidates = {(x+dx,y+dy) for x,y in state for dx in (-1,0,1) for dy in (-1,0,1)}
                state = {(x,y) for x,y in candidates if table[sum(
                    ((x+dx,y+dy) in state) << (4+dx+3*dy) for dx in (-1,0,1) for dy in (-1,0,1))]}
                if ((state==seed)!=(t==period) or any(not(0<=x<width and 0<=y<height) for x,y in state)
                        or (statorless and t==1 and seed & state)):
                    raise RuntimeError("independent rule replay rejected transfer witness")
            yield dict(type="match",width=width,height=height,tested_period=period,
                       rule=rule,rows=rows,population=len(seed))
            return
        for nxt in adj[k]:
            reverse = (nxt%nr)*nr + nxt//nr
            if dist[reverse]>=remaining: continue
            if remaining>2:
                phase=phases[nxt%nr]
                if masks:
                    on,off=masks[len(chosen)]
                    if phase[0]&on!=on or phase[0]&off:continue
                chosen.append(phase)
            yield from visit(nxt,remaining-1)
            if remaining>2: chosen.pop()
    yield from visit(0,long+2)


def search(spec,use_layers=False,factored=False):
    limit = spec.get("limit",0)
    if type(limit)!=int or limit<0 or type(spec.get("count_only",False))!=bool:
        raise ValueError("invalid limit or count_only flag")
    if limit and spec.get("count_only"):
        raise ValueError("limit is only meaningful for witness enumeration")
    summary = count(dict({k:v for k,v in spec.items() if k!="limit"},count_only=True),use_layers,factored)
    if not spec.get("count_only") and summary["solutions"]:
        emitted = 0
        for hit in witnesses(summary["rule"],spec["width"],spec["height"],
                             spec.get("period",1),spec.get("statorless",False),
                             layered.fixed_rows(spec,spec["width"],spec["height"])):
            yield hit
            emitted+=1
            if limit and emitted==limit: break
        if emitted!=min(limit or summary["solutions"],summary["solutions"]):
            raise RuntimeError("witness stream disagrees with the PL count")
        if emitted<summary["solutions"]:
            summary.update(solutions=emitted,total_solutions=summary["solutions"],exhaustive=False,stop="limit")
    yield summary
