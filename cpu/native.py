"""Run the 16x16 feature query on the ARM cores. Python 3.8+, C library required."""
import argparse
import ctypes as ct
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from life_search import MOD, Query, initial, rle, witness


DEFAULT_LIBRARY = Path(__file__).resolve().with_name("liblife_cpu.so")
U32, I32, RowArray = ct.c_uint32, ct.c_int32, ct.c_uint16 * 16


class Config(ct.Structure):
    _fields_ = [(k, U32) for k in ("first", "count", "stride", "seed_mask", "transient", "period")] + [
        ("dx", I32), ("dy", I32), ("min_pop", U32), ("max_pop", U32), ("primitive", U32),
        ("fixed", RowArray), ("live", RowArray), ("dead", RowArray)]


class Result(ct.Structure):
    _fields_ = [("hits", U32), ("samples", U32), ("state_trials", U32)]


def _rows(cells):
    rows = RowArray()
    for x, y in cells:
        rows[y] |= 1 << x
    return rows


def search_cpu(q, samples=0, workers=2, library=None):
    """Count all matching seed IDs, returning the first requested replayed witnesses."""
    if not isinstance(q, Query):
        # Running life_search.py directly gives its Query class module __main__.
        q = Query.from_dict(vars(q))
    if type(workers) is not int or workers < 1:
        raise ValueError("expected a positive integer worker count")
    if type(samples) is not int or samples < 0:
        raise ValueError("samples must be a non-negative integer")
    so = ct.CDLL(str(Path(library or DEFAULT_LIBRARY).resolve()))
    scan_function = so.life_cpu_scan_statorless if q.statorless else so.life_cpu_scan
    scan_function.argtypes = [ct.POINTER(Config), ct.POINTER(U32), U32, ct.POINTER(Result)]
    scan_function.restype = None
    so.life_cpu_engine.argtypes = []
    so.life_cpu_engine.restype = ct.c_char_p
    fixed, live, dead = map(_rows, (q.fixed, q.live, q.dead))

    def scan(chunk):
        start_id, count = chunk
        cfg = Config(start_id, count, q.stride, q.seed_mask, q.transient,
                     q.period, q.dx, q.dy, q.min_pop, q.max_pop, getattr(q, "primitive", False),
                     fixed, live, dead)
        capacity = min(count, samples)
        out = (U32 * capacity)()
        stats = Result()
        scan_function(ct.byref(cfg), out, capacity, ct.byref(stats))
        return stats.hits, stats.state_trials, out[:stats.samples]

    workers = min(workers, q.count)
    # Several ordered chunks balance irregular predicate hit rates. A small query
    # uses one call so the Python thread startup cost does not swamp the work.
    splits = min(workers * 8, max(1, (q.count + 2047) // 2048)) if workers > 1 else 1
    workers = min(workers, splits)
    chunks = []
    for i in range(splits):
        begin, end = q.count * i // splits, q.count * (i+1) // splits
        chunks.append(((q.first + begin*q.stride) % MOD, end - begin))
    start = time.perf_counter()
    if workers == 1:
        results = [scan(c) for c in chunks]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(scan, chunks))
    elapsed = time.perf_counter()-start
    data = dict(processed=q.count, hits=sum(r[0] for r in results), workers=workers,
                engine=so.life_cpu_engine().decode("ascii"), state_trials=sum(r[1] for r in results),
                batch_seconds=elapsed, candidates_per_second=q.count/elapsed)
    if samples:
        examples = []
        for _, _, ids in results:
            for seed in ids[:samples-len(examples)]:
                target = witness(q, seed)
                if target is None:
                    raise RuntimeError("sparse oracle rejected native witness {}".format(seed))
                origin = [min(x for x, _ in target), min(y for _, y in target)] if target else []
                examples.append(dict(seed=seed, population=len(target), origin=origin,
                                     rle=rle(target), initial_rle=rle(initial(q, seed))))
            if len(examples) >= samples:
                break
        if len(examples) != min(samples, data["hits"]):
            raise RuntimeError("native sample count differs from native hit count")
        data["samples"] = examples
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("query", type=Path)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--samples", type=int, default=0)
    p.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    args = p.parse_args()
    q = Query.from_dict(json.loads(args.query.read_text()))
    print(json.dumps(search_cpu(q, args.samples, args.workers, args.library), indent=2))
