"""Reusable geometry for exact count queries. Each count evaluates fresh parameters."""
import ctypes as C
import math
from pathlib import Path
import sys

from general.native import Plan, Unsupported, native_search
from general.search import parse


class LocalCell(C.Structure):
    _fields_=[("known",C.c_int),("unknown",C.c_int),("center",C.c_int)]


class CPUBackend:
    def __init__(self):
        name="bitboard.dll" if sys.platform=="win32" else "libbitboard.so"
        self.dll=C.CDLL(str(Path(__file__).with_name(name)))
        scan=self.dll.general_prepared_count
        scan.argtypes=[C.POINTER(Plan),C.c_uint32]+[C.c_int]*5
        scan.restype=C.c_int
        local=self.dll.general_local_counts
        local.argtypes=[C.POINTER(LocalCell),C.c_int,C.c_uint64,C.POINTER(C.c_uint32)]
        local.restype=None
        batch=self.dll.general_local_batch
        batch.argtypes=[C.POINTER(LocalCell),C.c_int,C.c_uint,C.c_uint,C.c_int,
                        C.POINTER(C.c_uint64),C.POINTER(C.c_uint32)]
        batch.restype=C.c_int

    def prepare_grid(self,plan):
        return C.pointer(plan)

    def grid(self,handle,first,weight,count,index,lo,hi):
        return self.dll.general_prepared_count(handle,first,weight,count,index,lo,hi)

    def prepare_local(self,cells):
        return cells

    def notebook_callable(self,layout,ignored):
        if ignored>32768: return None
        try:
            from general import _local_native
        except ImportError:
            return None
        return _local_native.make(layout,ignored)

    def local(self,handle,n,bits,out):
        self.dll.general_local_counts(handle,n,bits,out)

    def setup_batch(self,handle,n,ignored,words,size,inputs,outputs):
        fn=self.dll.general_local_batch
        return lambda:fn(handle,n,ignored,words,size,inputs,outputs)


class PreparedGrid:
    def __init__(self,plan,ranges,ignored,backend):
        self._plan=plan
        self._ranges=ranges
        self._ignored=ignored
        self._backend=backend
        self._handle=backend.prepare_grid(plan)
        self.checkpoints=tuple(plan.checks[i].at for i in range(plan.nchecks))

    def count(self,population=None):
        """Override (future checkpoint index, lower, upper) for this call only."""
        index,lo,hi=-1,0,0
        if population is not None:
            index,lo,hi=population
            if not all(type(v) is int for v in (index,lo,hi)) or not (
                    0<=index<len(self.checkpoints) and 0<=lo<=hi):
                raise ValueError("invalid checkpoint index or inclusive population interval")
            if self._ignored:
                raise ValueError("whole-state population cannot be added to a cone-pruned query")
            bound=self._plan.words*self._plan.height*32
            if lo>bound: return 0
            hi=min(hi,bound)
        hits=0
        for weight,first,n in self._ranges:
            value=self._backend.grid(self._handle,first,weight,n,index,lo,hi)
            if value<0: raise RuntimeError("prepared search failed")
            hits+=value
        return hits<<self._ignored


class PreparedLocal:
    def __init__(self,sites,cells,ignored,default,backend):
        self.sites=tuple(sites)
        self._cells=(LocalCell*len(cells))(*cells)
        self._ignored=ignored
        self._default=default
        self._backend=backend
        self._handle=backend.prepare_local(self._cells)
        make=getattr(backend,"notebook_callable",None)
        self._notebook=(make(b"".join(bytes((c.known,c.unknown,c.center)) for c in cells),ignored)
                        if make else None)

    def batch(self,size):
        """Allocate caller-writable templates and packed exact integer results."""
        if type(size) is not int or not 1<=size<=65536:
            raise ValueError("batch size must be in 1..65536")
        return LocalBatch(self,size)

    def count(self,template_bits=None):
        """Bit i selects live (1) or dead (0) at sites[i] in generation one."""
        n=len(self.sites)
        bits=self._default if template_bits is None else template_bits
        if self._notebook is not None:
            return self._notebook(bits)
        if type(bits) is not int or not 0<=bits<1<<n:
            raise ValueError("template_bits must fit the prepared observation sites")
        out=(C.c_uint32*n)()
        self._backend.local(self._handle,n,bits,out)
        return math.prod(out)<<self._ignored


class LocalBatch:
    """Persistent buffers for independent one-step queries, one invocation at a time."""
    def __init__(self,plan,size):
        n=len(plan.sites)
        unknown=plan._ignored+sum(c.unknown+(c.center==2) for c in plan._cells)
        self.words=unknown//32+1
        if self.words*size>4_000_000: raise ValueError("batch reply exceeds 16 MB")
        self.templates=(C.c_uint64*size)()
        self.counts=(C.c_uint32*(size*self.words))()
        self._run=plan._backend.setup_batch(plan._handle,n,plan._ignored,self.words,size,
                                            self.templates,self.counts)

    def run(self):
        """Read current templates, freshly compute every count and fill counts."""
        if self._run()!=0: raise RuntimeError("invalid template bits or failed local batch")

    def value(self,index):
        if type(index) is not int or not 0<=index<len(self.templates): raise IndexError(index)
        start=index*self.words
        return sum(int(self.counts[start+j])<<(32*j) for j in range(self.words))


def local_layout(parsed,backend):
    fixed,free,checks,shifts,t=parsed
    if t!=1 or shifts or set(checks)!={1}:
        return None
    live,dead=set(),set()
    for c in checks[1]:
        if set(c)-{"live","dead"}: return None
        live.update(c.get("live",())); dead.update(c.get("dead",()))
    sites=sorted(live|dead)
    if not 0<len(sites)<=64 or live&dead: return None
    unknown=set(free); used=set(); cells=[]
    for x,y in sites:
        neighbors={(x+i,y+j) for i in (-1,0,1) for j in (-1,0,1) if i or j}
        variables=unknown & (neighbors | {(x,y)})
        if variables & used: return None
        used.update(variables)
        center=2 if (x,y) in unknown else int((x,y) in fixed)
        cells.append(LocalCell(len(neighbors&fixed),len(neighbors&unknown),center))
    bits=sum(1<<i for i,p in enumerate(sites) if p in live)
    return PreparedLocal(sites,cells,len(unknown)-len(used),bits,backend)


def prepare_general(spec,backend=None):
    """Prepare reusable geometry. No seed is tested during preparation.

    Supports compact finite native multi-time queries and independent one-step
    local outputs. Unsupported or statically resolved domains are reported.
    """
    backend=CPUBackend() if backend is None else backend
    parsed=parse(spec)
    out=local_layout(parsed,backend)
    if out is not None: return out
    if not parsed[-1]: raise ValueError("prepared multi-time search requires a future observation")
    # A future population override observes the entire state. Dropping fixed
    # or free cells outside a local cone would change its meaning.
    fixed,free,checks,translations,horizon=parsed
    if not translations and not any(t and ("exact" in c or "min_pop" in c or "max_pop" in c)
                                    for t,group in checks.items() for c in group):
        checks={t:list(group) for t,group in checks.items()}
        checks[horizon]=[dict(c,min_pop=0) for c in checks[horizon]]
        parsed=fixed,free,checks,translations,horizon
    try:
        out=native_search(parsed,0,None,True,None,force=True,
                          capture=lambda p,r,n:PreparedGrid(p,r,n,backend))
    except Unsupported as exc:
        raise ValueError(str(exc)) from exc
    if not isinstance(out,PreparedGrid):
        raise ValueError("query has contradictory static constraints or resolves without a native plan")
    return out
