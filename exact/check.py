"""Compare life-exact JSON output with a scalar, infinite-plane reference.

Run: python3 exact/check.py /path/to/life-exact
"""
import argparse
import collections
import itertools
import json
import subprocess
from pathlib import Path


def step(live):
    neighbors = collections.Counter(
        (x + i, y + j) for x, y in live
        for i, j in itertools.product((-1, 0, 1), repeat=2) if i or j)
    return {p for p, n in neighbors.items() if n == 3 or (n == 2 and p in live)}


def connected(live):
    frontier = {next(iter(live))}
    seen = set()
    while frontier:
        seen.update(frontier)
        frontier = {(x+i, y+j) for x,y in frontier
                    for i,j in itertools.product((-1, 0, 1), repeat=2)} & live - seen
    return seen == live


def reference(w, h, p, pins_on=(), pins_off=(), population=None, tight=False,
              symmetry=False, only_connected=False, any_period=False, statorless=False):
    good = set()
    for bits in range(1, 1 << (w * h)):
        live = {(x, y) for y in range(h) for x in range(w) if bits & (1 << (x + y*w))}
        if (population is not None and len(live) != population
                or not set(pins_on) <= live or set(pins_off) & live):
            continue
        if symmetry and any((w-1-x,y) not in live for x,y in live):
            continue
        if only_connected and not connected(live):
            continue
        grid, union, common = live, set(live), set(live)
        for t in range(1, p+1):
            grid = step(grid)
            if any(x < 0 or x >= w or y < 0 or y >= h for x,y in grid):
                break
            if t < p and grid == live and not any_period:
                break
            union.update(grid)
            common.intersection_update(grid)
        else:
            if grid != live or (statorless and common):
                continue
            if tight and not ({0, w-1} <= {x for x,y in union} and {0,h-1} <= {y for x,y in union}):
                continue
            good.add(tuple((bits >> (y*w)) & ((1 << w)-1) for y in range(h)))
    return good


def test(binary, w, h, p, **kwargs):
    argv = [binary, "--width", str(w), "--height", str(h), "--period", str(p)]
    for k, opt in (("tight","--tight"), ("symmetry","--symmetry-x"),
                   ("only_connected","--connected"), ("any_period","--any-period"), ("statorless","--statorless")):
        if kwargs.get(k):
            argv.append(opt)
    for k,opt in (("pins_on","--on"),("pins_off","--off")):
        for x,y in kwargs.get(k,()):
            argv += [opt, "{},{}".format(x,y)]
    if "population" in kwargs:
        argv += ["--population", str(kwargs["population"])]
    result = subprocess.check_output(argv, universal_newlines=True)
    records = [json.loads(line) for line in result.splitlines()]
    expected = reference(w, h, p, **kwargs)
    actual = {tuple(r["rows"]) for r in records[:-1]}
    assert actual == expected, (argv, actual - expected, expected - actual)
    assert records[-1]["solutions"] == len(records)-1 == len(expected)
    assert records[-1]["exhaustive"] and records[-1]["stop"] == "complete"
    counts = json.loads(subprocess.check_output(argv + ["--count-only"], universal_newlines=True))
    assert counts["exhaustive"] and counts["solutions"] == len(expected), (argv, counts)
    print("{}x{} p{} {} => {}".format(w, h, p, kwargs, len(expected)))


def stator_examples(binary):
    from query import search_exact
    examples = Path(__file__).resolve().parents[1] / "examples"
    cases = [("phoenix", 2, [8,40,2,192,3,64,20,16]),
             ("mazing", 1, [0,24,10,65,98,0,40,16]),
             ("pentadecathlon", 1, [0,0,0,1056,7128,1056,0,0,0])]
    for name, count, expected in cases:
        spec = json.loads((examples / ("statorless_" + name + ".json")).read_text())
        records = list(search_exact(spec, binary))
        assert records[-1]["exhaustive"] and records[-1]["solutions"] == count
        assert expected in [r["rows"] for r in records[:-1]]
        for record in records[:-1]:
            p = record["tested_period"]
            grid = {(x,y) for y,row in enumerate(record["rows"]) for x in range(record["width"]) if row & (1<<x)}
            initial, common = grid, set(grid)
            for t in range(1,p+1):
                grid = step(grid)
                assert (grid == initial) == (t == p), (name,t)
                assert all(0<=x<record["width"] and 0<=y<record["height"] for x,y in grid)
                common &= grid
                if t == 1 and name == "mazing":
                    assert common  # Adjacent phases overlap in this statorless oscillator.
            assert not common
        print("{} p{} => {} verified statorless initial states".format(name,spec["period"],count))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    parser.add_argument("--extended", action="store_true", help="also enumerate all 65,536 4x4 seeds")
    args = parser.parse_args()
    for w,h,p in ((1,1,1), (2,3,1), (3,3,1), (3,3,2), (3,3,3), (3,3,4), (4,3,2), (3,4,2)):
        test(args.binary, w, h, p)
    test(args.binary, 4, 3, 1, tight=True, only_connected=True)
    test(args.binary, 3, 4, 1, tight=True, pins_on=[(0,1)], population=5)
    test(args.binary, 3, 4, 2, pins_on=[(1,1)], pins_off=[(0,0)], symmetry=True, population=3)
    test(args.binary, 3, 3, 4, any_period=True, tight=True)
    test(args.binary, 3, 3, 2, statorless=True)
    test(args.binary, 3, 3, 4, statorless=True)
    test(args.binary, 2, 6, 2, tight=True, any_period=True)
    test(args.binary, 2, 6, 2, population=4, pins_on=[(1,1)], pins_off=[(0,3)])
    stator_examples(args.binary)
    if args.extended:
        test(args.binary, 4, 4, 1)
        test(args.binary, 4, 4, 2)
    print("All exhaustive comparisons passed.")
