"""Four-generation diagonal recurrence on the independent Zynq P4 overlay."""
from contextlib import contextmanager
import ctypes as ct
from functools import lru_cache
from pathlib import Path
import threading
import time

from life_search import MOD, _overlay, initial, rle, witness


HERE = Path(__file__).resolve().parent
DEFAULT = HERE / "output" / "p4.bit"
LIBRARY = HERE / "libp4.so"
U32 = ct.c_uint32


def direct(q):
    cells = q.count.bit_length()-1
    return (q.count in (1<<20, MOD) and q.first == 0 and q.stride == 1 and
            q.seed_mask == MOD-1 and q.transient == 0 and q.period == 4 and
            abs(q.dx) == abs(q.dy) == 1 and not (q.fixed or q.live or q.dead) and
            not getattr(q,"statorless",False) and ((q.min_pop == 1 and q.max_pop >= cells) or
                                   (1 <= q.min_pop == q.max_pop <= 5)))

def supports(q):
    return (q.transient==0 and q.period==4 and abs(q.dx)==abs(q.dy)==1 and
            not getattr(q,"statorless",False) and all(5<=x<10 and 5<=y<10 for x,y in q.fixed) and
            (q.stride==1 or (q.seed_mask==MOD-1 and not q.fixed)))


def available():
    return DEFAULT.is_file() and DEFAULT.with_suffix(".hwh").is_file() and LIBRARY.is_file()


@lru_cache(maxsize=1)
def native():
    lib = ct.CDLL(str(LIBRARY))
    for fn in (lib.p4_run, lib.p4_ids):
        fn.restype = ct.c_int
    lib.p4_run.argtypes = [ct.c_void_p,U32,ct.POINTER(U32)]
    lib.p4_ids.argtypes = [ct.c_void_p,ct.POINTER(U32),U32]
    lib.p4_lift.argtypes = [ct.POINTER(U32),U32,ct.POINTER(U32),ct.POINTER(U32)]
    lib.p4_lift.restype = ct.c_int
    return lib


class P4Session:
    def __init__(self, device, mhz):
        self.device = device
        self.address = device.array.ctypes.data
        self.mhz = mhz
        self.lanes = device.read(44)
        self.library = native()
        self.words = (U32*5)()
        self.lock = threading.Lock()
        self.active = U32(1)
        try:
            from fpga_optimized import _p4
        except ImportError:
            _p4 = None
        self.fast_module = _p4
        self.fast_cache = (None,None)

    def prepare(self,q):
        """Prepare immutable query metadata; every invocation starts a new PL job."""
        if not supports(q):
            raise ValueError("unsupported P4 diagonal recurrence query")
        if not self.fast_module or not direct(q):
            return lambda: self.run(q)
        pop=q.min_pop if q.min_pop==q.max_pop else 0
        cfg=int(q.count==MOD)|(pop<<1)|(int(q.dx<0)<<4)|(int(q.dy<0)<<5)
        base=dict(engine="fpga-p4",processed=q.count,lanes=self.lanes,clock_mhz=self.mhz)
        run=self.fast_module.run
        count=q.count
        def invoke():
            with self.lock:
                if not self.address:
                    raise RuntimeError("P4 session is closed")
                return run(self.address,cfg,count,base)
        self.fast_cache=(q,invoke)
        return invoke

    def prepare_count(self,q):
        """Return a callable that recomputes and returns (hits, sum_of_seed_ids)."""
        if not supports(q):
            raise ValueError("unsupported P4 diagonal recurrence query")
        if self.fast_module and direct(q):
            pop=q.min_pop if q.min_pop==q.max_pop else 0
            cfg=int(q.count==MOD)|(pop<<1)|(int(q.dx<0)<<4)|(int(q.dy<0)<<5)
            return self.fast_module.prepare_count(self.address,cfg,ct.addressof(self.active),
                                                  self.active,self.lock)
        def count():
            result=self.run(q)
            return result["hits"],result["sum_ids"]
        return count

    @contextmanager
    def _shared_access(self):
        with self.lock:
            if not self.address:
                raise RuntimeError("P4 session is closed")
            self.active.value=2
            try:
                yield
            finally:
                self.active.value=1

    def run(self, q, sample_limit=0):
        if type(sample_limit) is not int or sample_limit < 0:
            raise ValueError("sample_limit must be a non-negative integer")
        if not sample_limit and self.fast_module:
            cached_query,cached_call=self.fast_cache
            if q is cached_query:
                return cached_call()
            if direct(q):
                return self.prepare(q)()
        if not direct(q):
            if not supports(q):
                raise ValueError("P4 backend requires a supported diagonal four-generation query")
            return self.filtered(q,sample_limit)
        pop = q.min_pop if q.min_pop == q.max_pop else 0
        flip = int(q.dx < 0) + 2*int(q.dy < 0)
        config = int(q.count == MOD) | (pop<<1) | (flip<<4)
        with self._shared_access():
            started = time.perf_counter()
            err = self.library.p4_run(self.address, config, self.words)
            if err:
                raise OSError(-err,"P4 FPGA query failed")
            hits, low, high, cycles, reps = self.words
            elapsed = time.perf_counter() - started
            result = dict(engine="fpga-p4", processed=q.count, representatives=reps, hits=hits,
                          sum_ids=low+(high<<32), active_cycles=cycles, lanes=self.lanes,
                          clock_mhz=self.mhz, batch_seconds=elapsed, candidates_per_second=q.count/elapsed)
            if sample_limit:
                # All IDs fit when each lane has at most 64 successes.
                if hits > self.lanes * 64:
                    n = -28
                else:
                    ids = (U32*hits)()
                    n = self.library.p4_ids(self.address, ids, hits)
                if n == -28:
                    from cpu.native import search_cpu
                    fallback = search_cpu(q,sample_limit)
                    if fallback["hits"] != hits:
                        raise RuntimeError("P4 and witness fallback counts differ")
                    result["samples"] = fallback["samples"]
                elif n != hits:
                    raise RuntimeError("P4 count and witness table disagree")
                else:
                    sorted_ids = sorted(ids)
                    if len(set(sorted_ids)) != hits or sum(sorted_ids) != result["sum_ids"]:
                        raise RuntimeError("P4 captured IDs differ from aggregate")
                    samples = []
                    for seed in sorted_ids[:sample_limit]:
                        cells = witness(q, seed)
                        if cells is None:
                            raise RuntimeError(f"independent replay rejected seed {seed}")
                        samples.append(dict(seed=seed, population=len(cells),
                                            origin=[min(x for x,y in cells), min(y for x,y in cells)],
                                            rle=rle(cells), initial_rle=rle(initial(q, seed))))
                    result["samples"] = samples
            return result

    def filtered(self,q,limit):
        from fpga_optimized.filter import lift,tile_bits
        started=time.perf_counter()
        if not self.address:
            raise RuntimeError("P4 session is closed")
        small=(q.stride==1 and q.first+q.count<=1<<20 and all(y<9 for x,y in q.fixed))
        pop=q.min_pop if 1<=q.min_pop==q.max_pop<=5 else 0
        fixed,on,off=tile_bits(q.fixed),tile_bits(q.live),tile_bits(q.dead)
        variable=q.seed_mask & ~fixed
        possible=(fixed|variable) & ((1<<20)-1 if small else MOD-1)
        if (len(q.live)!=bin(on).count("1") or on&~possible or fixed&off or
                q.max_pop<bin(fixed|on).count("1") or q.min_pop>bin(possible & ~off).count("1")):
            elapsed=time.perf_counter()-started
            result=dict(engine="fpga-p4",processed=q.count,hits=0,sum_ids=0,lanes=self.lanes,
                        clock_mhz=self.mhz,active_cycles=0,representatives=0,
                        batch_seconds=elapsed,candidates_per_second=q.count/elapsed)
            if limit: result["samples"]=[]
            return result
        # Serialize the count and the ID capture as a single hardware request.
        with self._shared_access():
            cfg=int(not small)|(pop<<1)|(int(q.dx<0)<<4)|(int(q.dy<0)<<5)
            err=self.library.p4_run(self.address,cfg,self.words)
            if err:
                raise OSError(-err,"P4 FPGA query failed")
            n,lo,hi,cycles,reps=self.words
            ids=(U32*min(n,self.lanes*64))()
            actual=self.library.p4_ids(self.address,ids,len(ids))
            if actual==-28:
                from cpu.native import search_cpu
                return search_cpu(q,limit)
            if actual!=n or sum(ids)!=lo+(hi<<32):
                raise RuntimeError("P4 pattern ID capture differs from aggregate")
        if limit:
            patterns=list(ids)
            if q.min_pop==0:
                patterns.append(0)
            hits,total,seeds=lift(q,patterns,limit)
        else:
            config=(U32*9)(q.first,q.count,q.stride,fixed,variable,on,off,q.min_pop,q.max_pop)
            aggregate=(U32*3)()
            self.library.p4_lift(ids,n,config,aggregate)
            hits,total=aggregate[0],aggregate[1]+(aggregate[2]<<32)
        elapsed=time.perf_counter()-started
        result=dict(engine="fpga-p4",processed=q.count,hits=hits,sum_ids=total,lanes=self.lanes,
                    clock_mhz=self.mhz,active_cycles=cycles,representatives=reps,
                    batch_seconds=elapsed,candidates_per_second=q.count/elapsed)
        if limit:
            samples=[]
            for seed in seeds:
                cells=witness(q,seed)
                if cells is None:
                    raise RuntimeError(f"independent replay rejected seed {seed}")
                origin=[min(x for x,y in cells),min(y for x,y in cells)] if cells else []
                samples.append(dict(seed=seed,population=len(cells),origin=origin,
                                    rle=rle(cells),initial_rle=rle(initial(q,seed))))
            result["samples"]=samples
        return result


@contextmanager
def session(bitfile=DEFAULT,force_download=False):
    import fcntl
    from pynq import MMIO
    bitfile=Path(bitfile).resolve()
    hwh=bitfile.with_suffix(".hwh")
    with open("/tmp/pynq-life-search.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        overlay=_overlay(bitfile,bitfile.stat().st_mtime_ns,hwh.stat().st_mtime_ns)
        if force_download or not overlay.is_loaded():
            overlay.download()
        ip=overlay.ip_dict["p4_search_0"]
        dev=MMIO(ip["phys_addr"],ip["addr_range"])
        if dev.read(0)!=0x50345331:
            raise RuntimeError("incorrect P4 accelerator at expected address")
        ref_file=next(Path("/proc/device-tree").glob("amba/slcr@*/clkc@*/ps-clk-frequency"))
        ref_hz=int.from_bytes(ref_file.read_bytes(),"big")
        slcr=MMIO(0xf8000000,0x200)
        fclk=slcr.read(0x170)
        pll=slcr.read((0x108,0x108,0x100,0x104)[(fclk>>4)&3])
        multiplier=1 if pll&16 else (pll>>12)&127
        mhz=ref_hz*multiplier/(((fclk>>8)&63)*((fclk>>20)&63)*1e6)
        impl=P4Session(dev,mhz)
        try:
            yield impl
        finally:
            with impl.lock:
                impl.active.value=0
                impl.address=0
                impl.fast_cache=(None,None)


def search(q, sample_limit=0, bitfile=DEFAULT):
    started=time.perf_counter()
    with session(bitfile) as active:
        result=active.run(q,sample_limit)
    result["request_seconds"]=time.perf_counter()-started
    return result
