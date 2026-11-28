"""Feature-driven Conway Life search on the Zynq PL. Python 3.8+."""

import argparse
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, fields
from functools import lru_cache
import json
import math
from pathlib import Path
import time


SIDE = 16
MOD = 1 << 25
HERE = Path(__file__).resolve().parent
BITFILE = HERE / "fpga" / "output" / "life.bit"


@dataclass(frozen=True)
class Query:
    first: int = 0
    count: int = MOD
    stride: int = 1
    seed_mask: int = MOD - 1
    transient: int = 0
    period: int = 1
    dx: int = 0
    dy: int = 0
    primitive: bool = False
    min_pop: int = 1
    max_pop: int = 256
    fixed: tuple = ()
    live: tuple = ()
    dead: tuple = ()
    statorless: bool = False

    def __post_init__(self):
        bounds = dict(first=(0, MOD - 1), count=(1, MOD), stride=(1, MOD - 1),
                      seed_mask=(0, MOD - 1), transient=(0, 65535), period=(0, 65535),
                      dx=(-1, 1), dy=(-1, 1), min_pop=(0, 256), max_pop=(0, 256))
        for name, (lo, hi) in bounds.items():
            n = getattr(self, name)
            if type(n) is not int or not lo <= n <= hi:
                raise ValueError(f"{name} must be an integer in [{lo}, {hi}]")
        if self.count > MOD // math.gcd(self.stride, MOD):
            raise ValueError("stride repeats seed IDs before count is exhausted")
        if self.min_pop > self.max_pop or (not self.period and (self.dx or self.dy)):
            raise ValueError("invalid population interval or displacement with zero period")
        if type(self.primitive) is not bool or (self.primitive and
                                                (not self.period or self.dx or self.dy)):
            raise ValueError("primitive requires a stationary positive-period query")
        if type(self.statorless) is not bool or (self.statorless and
                                                (self.period < 2 or self.dx or self.dy)):
            raise ValueError("statorless requires zero displacement and a period of at least two")
        if self.statorless:
            object.__setattr__(self, "primitive", True)
        for name in ("fixed", "live", "dead"):
            coords = getattr(self, name)
            if not isinstance(coords, (tuple, list)):
                raise ValueError(f"{name} must contain [x,y] pairs")
            for point in coords:
                if not (isinstance(point, (tuple, list)) and len(point) == 2 and
                        all(type(v) is int and 0 <= v < SIDE for v in point)):
                    raise ValueError(f"{name} coordinates must be integers in [0,15]")
            object.__setattr__(self, name, tuple(sorted(set(map(tuple, coords)))))
        if set(self.live) & set(self.dead):
            raise ValueError("overlapping required live and dead cells")

    @classmethod
    def from_dict(cls, config):
        if not isinstance(config, dict) or set(config) - {f.name for f in fields(cls)}:
            raise ValueError("query must be an object containing only supported fields")
        return cls(**config)


def initial(q, seed):
    bits = seed & q.seed_mask
    return set(q.fixed) | {(5 + i % 5, 5 + i // 5) for i in range(25) if bits >> i & 1}


def evolve(cells):
    adjacent = Counter((x + dx, y + dy) for x, y in cells
                       for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)
    return {p for p, n in adjacent.items() if n == 3 or n == 2 and p in cells}


def witness(q, seed):
    """Independent sparse infinite-plane replay; returns the state at T for a hit."""
    cells = initial(q, seed)
    target = persistent = None
    for g in range(q.transient + q.period + 1):
        if any(x <= 0 or x >= 15 or y <= 0 or y >= 15 for x, y in cells):
            return None
        if g == q.transient:
            if not (q.min_pop <= len(cells) <= q.max_pop and
                    set(q.live) <= cells and not set(q.dead) & cells):
                return None
            target = cells
            if q.statorless:
                persistent = cells.copy()
        elif q.primitive and q.transient < g < q.transient + q.period and cells == target:
            return None
        if g == q.transient + q.period:
            if (q.statorless and persistent) or (q.period and cells != {
                    (x + q.dx, y + q.dy) for x, y in target}):
                return None
            return target
        if persistent is not None:
            persistent.intersection_update(cells)
        cells = evolve(cells)


def rle(cells):
    """Normalized RLE, with origin supplied separately by the caller."""
    from itertools import groupby
    if not cells:
        return "x = 0, y = 0, rule = B3/S23\n!"
    xs, ys = zip(*cells)
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    rows = ["".join("o" if (x, y) in cells else "b" for x in range(x0, x1 + 1)).rstrip("b")
            for y in range(y0, y1 + 1)]
    body = []
    for value, group in groupby("$".join(rows)):
        n = sum(1 for _ in group)
        body.append((str(n) if n > 1 else "") + value)
    return f"x = {x1-x0+1}, y = {y1-y0+1}, rule = B3/S23\n" + "".join(body) + "!"


def packed(cells):
    words = [0] * 8
    for x, y in cells:
        words[y // 2] |= 1 << (x + 16 * (y % 2))
    return words


@lru_cache(maxsize=2)
def _overlay(bitfile, bit_revision, hwh_revision):
    from pynq import Overlay
    return Overlay(str(bitfile), download=False)


@contextmanager
def accelerator(bitfile=BITFILE):
    import fcntl
    from pynq import MMIO
    bitfile = Path(bitfile).resolve()
    if not bitfile.is_file() or not bitfile.with_suffix(".hwh").is_file():
        raise FileNotFoundError(f"overlay pair required at {bitfile}")
    with open("/tmp/pynq-life-search.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        overlay = _overlay(bitfile, bitfile.stat().st_mtime_ns, bitfile.with_suffix(".hwh").stat().st_mtime_ns)
        if not overlay.is_loaded():
            overlay.download()
        ip = overlay.ip_dict["life_search_0"]
        device = MMIO(ip["phys_addr"], ip["addr_range"])
        geometry = device.read(0x3c)
        if (device.read(0) != 0x4c494631 or geometry >> 8 != 0x1005 or
                not 1 <= geometry & 255 <= 32):
            raise RuntimeError("Life accelerator ID or geometry mismatch")
        if device.read(4) & 1:
            # The file lock also covers each active run. A killed owner can leave the PL busy.
            device.write(4, 4)
        yield device, board_clock_mhz()


def board_clock_mhz():
    # The AC880 boots from a 33 1/3 MHz crystal. Read its live PLL and dividers.
    from pynq import MMIO
    ref_file = next(Path("/proc/device-tree").glob("amba/slcr@*/clkc@*/ps-clk-frequency"))
    ref_hz = int.from_bytes(ref_file.read_bytes(), "big")
    slcr = MMIO(0xf8000000, 0x200)
    fclk = slcr.read(0x170)
    pll = slcr.read((0x108, 0x108, 0x100, 0x104)[(fclk >> 4) & 3])
    multiplier = 1 if pll & 16 else ((pll >> 12) & 127)
    divisor = ((fclk >> 8) & 63) * ((fclk >> 20) & 63)
    return ref_hz * multiplier / (divisor * 1e6)


def configure(device, q, count_only):
    """Configure an idle accelerator under its lock. Caller starts the job."""
    lanes = device.read(0x3c) & 255
    caps = device.read(0xa0)
    if q.statorless:
        raise ValueError("use the auto or arm engine for a statorless seed query")
    if q.primitive and not caps & 2:
        raise ValueError("this bitstream does not implement the primitive-period filter")
    mode = (q.dx & 3) | ((q.dy & 3) << 2) | (16 if count_only else 0) | (32 * q.primitive)
    registers = [q.first, q.count, q.stride, q.seed_mask, q.transient | (q.period << 16),
                 q.min_pop | (q.max_pop << 16), mode]
    for i, value in enumerate(registers):
        device.write(8 + 4 * i, value)
    for base, cells in [(0x40, q.fixed), (0x60, q.live), (0x80, q.dead)]:
        for i, value in enumerate(packed(cells)):
            device.write(base + 4 * i, value)
    return lanes


def run_batch(device, q, clock_mhz, sample_limit=0, timeout=None):
    """Count an entire batch, or collect at most sample_limit independently verified hits."""
    started = time.perf_counter()
    lanes = configure(device, q, count_only=not sample_limit)
    if timeout is None:
        timeout = 30 + 5 * q.count * (q.transient + q.period + 32) / (lanes * clock_mhz * 1e6)
    deadline = started + timeout
    hits = []
    groups = (q.count + lanes - 1) // lanes
    fast = bool(device.read(0xa0) & 1)
    cycles_estimate = groups * ((4 if fast else 7) + q.transient + max(q.period - 3, 0))
    expected_done = time.perf_counter() + cycles_estimate / (clock_mhz * 1e6)
    device.write(4, 1)
    try:
        while True:
            status = device.read(4)
            if status & 2:
                paused = time.perf_counter()
                group, mask = device.read(0x24), device.read(0x28)
                for lane in range(lanes):
                    if mask & (1 << lane):
                        seed = (group + lane * q.stride) % MOD
                        target = witness(q, seed)
                        if target is None:
                            raise RuntimeError(f"CPU rejected hardware witness {seed}")
                        origin = [min(x for x, _ in target), min(y for _, y in target)] if target else []
                        hits.append(dict(seed=seed, population=len(target), origin=origin,
                                         rle=rle(target), initial_rle=rle(initial(q, seed))))
                        if len(hits) >= sample_limit:
                            return hits
                device.write(4, 2)
                deadline += time.perf_counter() - paused
            elif status & 4:
                break
            if time.perf_counter() > deadline:
                raise TimeoutError(f"PL timeout after {device.read(0x2c)} candidates")
            if not status & 2:
                if sample_limit:
                    time.sleep(0.0001)
                else:
                    # Autonomous count jobs take a known number of PL clocks. Sleep
                    # through most of the run, then read DONE for the measured finish.
                    left = expected_done - time.perf_counter()
                    if left > 0.0004:
                        time.sleep(min(0.05, left - 0.0003))
                    elif left < -0.001:
                        time.sleep(0.0001)
        elapsed = time.perf_counter() - started
        processed = device.read(0x2c)
        if processed != q.count:
            raise RuntimeError(f"batch processed {processed} / {q.count}")
        if sample_limit:
            return hits
        cycles = device.read(0x34) | (device.read(0x38) << 32)
        return dict(engine="fpga", processed=processed, hits=device.read(0x30), lanes=lanes, clock_mhz=clock_mhz,
                    active_cycles=cycles, batch_seconds=elapsed,
                    candidates_per_second=processed / elapsed)
    finally:
        if device.read(4) & 1:
            device.write(4, 4)


def choose_engine(q):
    """Select by query shape. The threshold is a heuristic for this Cortex-A9/PL pair."""
    if q.statorless or q.count <= 1024 or q.seed_mask == 0:
        return "arm"
    if q.transient or q.stride != 1:
        return "fpga"
    fixed, live, dead = map(set, (q.fixed, q.live, q.dead))
    variable = initial(q, MOD - 1) - fixed
    if not live <= fixed | variable or fixed & dead or not variable:
        return "arm"
    free = len(variable - live - dead)
    forced = len(fixed | live)
    # Bound the number of eligible IDs across the entire domain, including masked aliases.
    eligible = sum(math.comb(free, n) for n in range(free + 1) if q.min_pop <= forced+n <= q.max_pop)
    eligible <<= 25 - len(variable)
    if eligible * 400 <= q.count:
        return "arm"
    if not q.period and not (variable & (live | dead)) and q.min_pop <= forced and q.max_pop >= forced + free:
        return "arm"
    return "fpga"


def search(q, samples=0, bitfile=BITFILE, engine="auto"):
    if type(samples) is not int or samples < 0:
        raise ValueError("samples must be a non-negative integer")
    start = time.perf_counter()
    automatic = engine == "auto"
    if automatic and q.statorless and q.period == 2 and q.max_pop <= 3:
        # A nonempty recurrent triple must be a blinker (all 84 triples
        # in a 3x3 box suffice). Its center survives in both phases.
        elapsed=time.perf_counter()-start
        result=dict(engine="period-two-population-bound",processed=q.count,hits=0,sum_ids=0,
                    state_trials=0,batch_seconds=elapsed,request_seconds=elapsed,
                    candidates_per_second=q.count/max(elapsed,1e-12))
        if samples:
            result["samples"]=[]
        return result
    if automatic and (bitfile == BITFILE or Path(bitfile).resolve() == BITFILE.resolve()):
        if (q.period == 4 and q.dx and q.dy and q.count>1024 and q.seed_mask and
                (HERE / "fpga_optimized/output/p4.bit").is_file()):
            from fpga_optimized import search as diagonal
            if diagonal.supports(q) and diagonal.available():
                return diagonal.search(q,samples)
        if q.period == 2 and q.transient>=8 and q.count >= 32768 and (HERE / "long_search/output/long.bit").is_file():
            from long_search import search as precursors
            if precursors.supports(q) and precursors.available():
                if q.count == MOD and (HERE / "long_symmetric/output/long.bit").is_file():
                    from long_symmetric import search as orbits
                    if orbits.available():
                        return orbits.search(q,samples)
                return precursors.search(q,samples)
    if automatic:
        engine = choose_engine(q)
    if engine == "fpga":
        with accelerator(bitfile) as (device, mhz):
            if automatic and q.primitive and not device.read(0xa0) & 2:
                engine = "arm"
            else:
                stats = run_batch(device, q, mhz)
                if samples:
                    n = min(samples, stats["hits"])
                    stats["samples"] = run_batch(device, q, mhz, n) if n else []
                    if len(stats["samples"]) != n:
                        raise RuntimeError("count and witness passes disagree")
    if engine == "arm":
        from cpu.native import search_cpu
        stats = search_cpu(q, samples)
    elif engine != "fpga":
        raise ValueError("engine must be auto, fpga or arm")
    stats["request_seconds"] = time.perf_counter() - start
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", type=Path, help="JSON feature query")
    parser.add_argument("--samples", type=int, default=0, help="replay and return the first N hits")
    parser.add_argument("--bitfile", type=Path, default=BITFILE)
    parser.add_argument("--engine", choices=("auto", "fpga", "arm"), default="auto")
    args = parser.parse_args()
    print(json.dumps(search(Query.from_dict(json.loads(args.query.read_text())),
                            args.samples, args.bitfile, args.engine), ensure_ascii=False, indent=2))
