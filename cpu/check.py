"""Run native feature and seed ordering regressions against sparse infinite-plane replay."""
import argparse
from random import Random

from cpu.native import DEFAULT_LIBRARY, search_cpu
from life_search import MOD, Query, witness


def compare(q, library, workers=2, samples=None):
    ids = [(q.first + i*q.stride) % MOD for i in range(q.count)]
    expected = [i for i in ids if witness(q,i) is not None]
    if samples is None:
        samples = q.count
    got = search_cpu(q, samples, workers, library)
    assert got["hits"] == len(expected), (q, got["hits"], len(expected))
    assert [r["seed"] for r in got["samples"]] == expected[:samples], q


def main(library):
    # Include wrapping ranges, masked aliases, all-fixed and instant predicates,
    # both glide directions, intermediate-guard rejection and cycle fast-forward.
    compare(Query(first=MOD-55, count=160, period=0, min_pop=0, max_pop=5), library)
    compare(Query(first=MOD-23, count=240, stride=13, period=0, seed_mask=33,
                  fixed=[(5,5),(3,4)], live=[(5,5)], dead=[(5,6)]), library)
    compare(Query(count=12, seed_mask=0, stride=3, fixed=[(4,4),(4,5),(5,4),(5,5)],
                  min_pop=4, max_pop=4, transient=120, period=20), library)
    compare(Query(count=4, seed_mask=0, fixed=[(0,8)], transient=8, period=0), library)
    phoenix = [(3+x,3+y) for y,row in enumerate([8,40,2,192,3,64,20,16])
               for x in range(8) if row>>x & 1]
    for t in (0,1,3):
        q = Query(count=2, seed_mask=0, fixed=phoenix, transient=t, period=2, statorless=True)
        assert witness(q,0) is not None
        compare(q,library)
    # The central cell of a blinker is a stator. A period-2 oscillator
    # also cannot pass the minimum-period-4 requirement.
    for cells,p in [([(6,7),(7,7),(8,7)],2),(phoenix,4)]:
        q = Query(count=2, seed_mask=0, fixed=cells, period=p, statorless=True)
        assert witness(q,0) is None
        compare(q,library)
    compare(Query(count=20, seed_mask=0, fixed=[(1,5),(1,6),(1,7)], period=2), library)
    for dx in (-1,1):
        for dy in (-1,1):
            cells = [(7+dx*x, 7+dy*y) for x,y in [(1,0),(2,1),(0,2),(1,2),(2,2)]]
            compare(Query(count=3, seed_mask=0, fixed=cells, period=4, dx=dx, dy=dy), library)
    if "primitive" in Query.__dataclass_fields__:
        for p in (1,2,3,4,10):
            compare(Query(count=25, period=p, primitive=True), library)
    compare(Query(count=4300, period=0, min_pop=0), library, samples=40)
    rng=Random(7020)
    for _ in range(45):
        period=rng.choice([0,1,2,4,9])
        transient=rng.choice([0,0,1,3,8])
        dx,dy=(rng.randint(-1,1),rng.randint(-1,1)) if period else (0,0)
        if rng.randrange(2): dx,dy=0,0
        points=lambda n: [(rng.randrange(1,15),rng.randrange(1,15)) for _ in range(n)]
        live=set(points(rng.randrange(3)))
        compare(Query(first=rng.randrange(MOD), count=49, stride=rng.choice([1,1,2,7,4097]),
                      seed_mask=rng.getrandbits(25), transient=transient, period=period, dx=dx, dy=dy,
                      min_pop=rng.randrange(4), max_pop=rng.randrange(8,40),
                      fixed=points(rng.randrange(9)), live=tuple(live), dead=tuple(set(points(2))-live)),
                library)
    glider = search_cpu(Query(min_pop=5,max_pop=5,period=4,dx=1,dy=1),3,2,library)
    # Four phases x nine placements of the 3x3 southeast glider in a 5x5 seed.
    assert glider["hits"] == 36 and glider["state_trials"] == 53130, glider
    print("Passed native/scalar-oracle comparisons and full 25-bit glider count.")


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library", default=DEFAULT_LIBRARY)
    main(p.parse_args().library)
