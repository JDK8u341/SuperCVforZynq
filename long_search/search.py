"""Warm Zynq session for three-cell primitive P2 precursors with a guarded orbit."""
from contextlib import contextmanager
from pathlib import Path
import threading
import time

from life_search import MOD, _overlay, initial, rle, witness

DEFAULT = Path(__file__).resolve().parent / "output" / "long.bit"


def available():
    return DEFAULT.is_file() and DEFAULT.with_suffix(".hwh").is_file()


def supports(q):
    return (q.first == 0 and q.stride == 1 and q.seed_mask == MOD-1 and not q.fixed and
            not q.live and not q.dead and q.period == 2 and q.primitive and
            q.min_pop == q.max_pop == 3 and not q.statorless and not (q.dx or q.dy))


class LongSession:
    def __init__(self, dev, mhz):
        self.dev = dev
        self.mhz = mhz
        self.lanes = dev.read(48)
        self.lock = threading.Lock()

    def _scan(self, count, horizon, capture):
        d = self.dev
        d.write(8, count)
        d.write(12, horizon)
        d.write(16, int(capture))
        d.write(4, 1)
        timeout = 5 + count*(horizon+12)/(self.lanes*self.mhz*1e6)*4
        deadline = time.monotonic()+timeout
        ids = []
        try:
            while not d.read(4) & 2:
                if time.monotonic() >= deadline:
                    raise TimeoutError("long-search PL timed out")
                if capture:
                    paused = d.read(24)
                    while paused:
                        bit = paused & -paused
                        d.write(20, bit.bit_length()-1)
                        ids.append(d.read(44))
                        d.write(4, 2)
                        paused -= bit
                elif count >= 32768:
                    time.sleep(0.0001)
            hits = checksum = 0
            for lane in range(self.lanes):
                d.write(20, lane)
                hits += d.read(32)
                checksum += d.read(36) + (d.read(40) << 32)
            return hits, checksum, d.read(28), ids
        finally:
            if d.read(4) & 1:
                d.write(4, 4)

    def run(self, q, sample_limit=0):
        if not supports(q):
            raise ValueError("expected a contiguous three-cell primitive P2 precursor query")
        if type(sample_limit) is not int or sample_limit < 0:
            raise ValueError("sample_limit must be a nonnegative integer")
        with self.lock:
            if self.dev is None:
                raise RuntimeError("long-search session is closed")
            before = time.perf_counter()
            hits, checksum, cycles, _ = self._scan(q.count, q.transient, False)
            elapsed = time.perf_counter()-before
            result = dict(engine="fpga-long", processed=q.count, hits=hits, sum_ids=checksum,
                          active_cycles=cycles, lanes=self.lanes, clock_mhz=self.mhz,
                          batch_seconds=elapsed, candidates_per_second=q.count/elapsed)
            if sample_limit:
                need = min(sample_limit, hits)
                ids = []
                prefix = min(q.count, max(64, need * 4))
                while len(ids) < need:
                    n, total, _, ids = self._scan(prefix, q.transient, True)
                    if len(ids) != n or sum(ids) != total or (prefix==q.count and n!=hits):
                        raise RuntimeError("long-search ID capture mismatch")
                    prefix = min(q.count, prefix*4)
                result["samples"] = []
                for seed in sorted(ids)[:need]:
                    cells = witness(q, seed)
                    if cells is None:
                        raise RuntimeError("sparse reference rejected a long-search witness")
                    result["samples"].append(dict(seed=seed, population=len(cells),
                        origin=[min(x for x,_ in cells),min(y for _,y in cells)],
                        rle=rle(cells), initial_rle=rle(initial(q,seed))))
            return result


@contextmanager
def session(bitfile=DEFAULT):
    import fcntl
    from pynq import MMIO
    from life_search import board_clock_mhz
    bitfile = Path(bitfile).resolve()
    with open("/tmp/pynq-life-search.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        ov = _overlay(bitfile,bitfile.stat().st_mtime_ns,bitfile.with_suffix(".hwh").stat().st_mtime_ns)
        if not ov.is_loaded():
            ov.download()
        ip = ov.ip_dict["long_search_0"]
        dev = MMIO(ip["phys_addr"],ip["addr_range"])
        if dev.read(0)!=0x4c4e4731 or not 1 <= dev.read(48) <= 32:
            raise RuntimeError("long-search accelerator not found")
        if dev.read(4) & 1:
            dev.write(4,4)
        impl = LongSession(dev,board_clock_mhz())
        try:
            yield impl
        finally:
            with impl.lock:
                impl.dev = None


def search(q, sample_limit=0):
    start = time.perf_counter()
    with session() as instance:
        result = instance.run(q,sample_limit)
    result["request_seconds"] = time.perf_counter()-start
    return result
