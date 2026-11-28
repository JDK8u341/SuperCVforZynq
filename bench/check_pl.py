"""Cross-check real FPGA counts and ordered seed witnesses on the infinite dead plane."""
from dataclasses import replace
import json
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from life_search import MOD, Query, accelerator, run_batch, witness


def regression_cases(primitive=False):
    # Known horizontal blinker, block and down-right glider encodings.
    for seed, period, dx, dy in [(7, 2, 0, 0), (99, 1, 0, 0), (7298, 4, 1, 1)]:
        q = Query(first=seed, count=1, period=period, dx=dx, dy=dy)
        assert witness(q, seed)
        yield q
    if primitive:
        for seed, transient, period, hit in [(99, 0, 1, True), (99, 3, 2, False),
                                            (7, 0, 2, True), (7, 1, 4, False), (7, 0, 3, False)]:
            q = Query(first=seed, count=1, transient=transient, period=period, primitive=True)
            assert (witness(q, seed) is not None) == hit
            yield q
    yield Query(first=MOD-6, count=35, stride=3, period=0, min_pop=0)
    yield Query(count=83, period=0, min_pop=0, seed_mask=0)
    yield Query(count=75, period=2, seed_mask=0, fixed=[(0, 8)])
    yield Query(count=31, transient=3, period=0, fixed=[(1, 5), (1, 6), (1, 7)],
                min_pop=0, max_pop=256)
    # The destination just outside the 14x14 interior must still participate in
    # translated equality, even though all hits have an empty outer ring.
    for p, dx, dy in [((1, 6), -1, 0), ((14, 6), 1, 0),
                      ((6, 1), 0, -1), ((6, 14), 0, 1)]:
        yield Query(count=1, seed_mask=0, fixed=[p], period=1, dx=dx, dy=dy)
    yield Query(count=9, period=0, min_pop=0, live=[(15, 5)])
    yield Query(count=9, period=0, min_pop=0, dead=[(15, 5)])
    yield Query(count=111, transient=2, period=0, live=[(7, 6)], dead=[(7, 7)],
                fixed=[(6, 6)], min_pop=1, max_pop=13)
    rng = random.Random(7020)
    for i in range(21):
        period = rng.choice([0, 0, 1, 2, 3, 4, 5, 12])
        q = Query(first=rng.randrange(MOD), count=rng.choice([1, 3, 7, 16, 33, 65, 99]),
                  stride=rng.randrange(1, MOD, 2), seed_mask=rng.randrange(MOD),
                  transient=rng.randrange(7), period=period,
                  min_pop=rng.randrange(4), max_pop=rng.randrange(10, 40))
        if period and i % 3:
            q = replace(q, dx=rng.randrange(-1, 2), dy=rng.randrange(-1, 2))
        yield q


def check(bitfile=None):
    jobs = candidates = matches = 0
    with (accelerator(bitfile) if bitfile else accelerator()) as (device, mhz):
        caps = device.read(0xa0)
        for q in regression_cases(bool(caps & 2)):
            ids = [(q.first + i * q.stride) % MOD for i in range(q.count)]
            expected = [s for s in ids if witness(q, s) is not None]
            stats = run_batch(device, q, mhz)
            observed = [hit["seed"] for hit in run_batch(device, q, mhz, q.count+1)]
            if expected != observed or stats["hits"] != len(expected):
                raise AssertionError((q, expected, observed, stats))
            groups = (q.count + stats["lanes"] - 1) // stats["lanes"]
            overhead, start = (4, 2) if caps & 1 else (7, 0)
            expected_cycles = start + groups * (overhead + q.transient + max(q.period - 3, 0))
            assert expected_cycles == stats["active_cycles"], (q, expected_cycles, stats)
            candidates += q.count
            matches += len(expected)
            jobs += 1
        census = {}
        for period, primitive, expected in [(1, False, 416), (2, False, 560), (2, True, 144)]:
            if primitive and not caps & 2:
                continue
            q = Query(period=period, primitive=primitive)
            row = run_batch(device, q, mhz)
            assert row["hits"] == expected, (q, row)
            census[f"p{period}" + ("_primitive" if primitive else "")] = row
    return dict(jobs=jobs, seed_cases=candidates, matches=matches, lanes=stats["lanes"],
                fclk_mhz=mhz, full_seed_census=census, result="pass")


if __name__ == "__main__":
    print(json.dumps(check(*sys.argv[1:])))
