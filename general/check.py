"""Compare exhaustive SAT seed sets with direct evolution of every seed assignment."""
import argparse
import itertools
import json
import math
from pathlib import Path
import random

from general.search import parse, replay, search_general
from life_search import evolve


def check(spec, solver, engine="auto"):
    parsed=parse(spec)
    fixed,free,_,_,_=parsed
    expected=set()
    for values in itertools.product((False,True), repeat=len(free)):
        chosen=frozenset(p for p,b in zip(free,values) if b)
        if replay(fixed | chosen,parsed): expected.add(chosen)
    result=search_general(spec,limit=0,timeout=60,solver=solver,engine=engine)
    actual=[frozenset(map(tuple,m["free_live"])) for m in result["solutions"]]
    assert result["exhaustive"] and len(actual)==len(expected) and set(actual)==expected, (spec,result)
    return result


def main(solver):
    # More than six free cells takes the Tseitin/adder path. Small seed repairs
    # exercise the specialized bit-parallel truth-table path and its projection.
    grid=[(x-18,y+210) for x in range(3) for y in range(3)]
    block=[(-18,210),(-17,210),(-18,211),(-17,211)]
    check(dict(free=grid,checkpoints=[dict(time=1,exact=block)]),solver)
    check(dict(free=grid,checkpoints=[dict(time=2,min_pop=2,max_pop=5,live=[grid[4]])],
               translations=[{"from":1,"to":3,"dx":0,"dy":0}]),solver)
    check(dict(free=grid,checkpoints=[dict(time=0,min_pop=5,max_pop=5)],
               translations=[{"from":8,"to":0,"dx":-2,"dy":-2}]),solver)
    check(dict(free=grid[:4],checkpoints=[dict(time=1,min_pop=1,dead=[grid[1]])]),solver)
    check(dict(free=grid[:3],checkpoints=[dict(time=2,exact=[])]),solver)
    check(dict(free=grid[:1],checkpoints=[dict(time=17,live=[(999999,-299)])]),solver)
    check(dict(free=grid[:3]),solver)
    check(dict(fixed=block+[(1234567,890)],checkpoints=[dict(time=50,exact=block)]),solver)
    check(dict(fixed=block,translations=[{"from":0,"to":1,"dx":47,"dy":0}]),solver)
    spec=json.loads(Path(__file__).resolve().with_name("gosper_recovery.json").read_text())
    gun=check(spec,solver)
    assert gun["hits"]==1 and {tuple(p) for p in gun["solutions"][0]["free_live"]}=={(14,5),(22,1)}
    initial=set(map(tuple,gun["solutions"][0]["seed"]))
    state=initial
    for _ in range(30): state=evolve(state)
    emitted=state-initial
    assert initial<=state and len(initial)==36 and len(emitted)==5
    for _ in range(4): emitted=evolve(emitted)
    assert emitted=={(x+1,y+1) for x,y in state-initial}
    partial=search_general(dict(free=grid[:2]),limit=1,timeout=60,solver=solver)
    assert partial["hits"]==1 and not partial["exhaustive"] and partial["stop"]=="limit"
    partial=search_general(dict(free=grid),limit=0,timeout=1e-12,solver=solver)
    assert not partial["exhaustive"] and partial["stop"]=="timeout"
    print("Passed brute-force seed-set comparisons, gun emission replay, limit and timeout checks.")


def native_checks():
    # A pattern crosses a 32-bit boundary either vertically or horizontally
    # depending on its translation anchor. Also test shifts exceeding a word.
    rng=random.Random(37401)
    for i in range(28):
        pts=[(x,y) for x in range(3) for y in range(3)]+[(32,0),(33,0),(34,0),(33,1)]
        fixed=set(rng.sample(pts,3))
        free=set(rng.sample(sorted(set(pts)-fixed),5))
        seed=fixed | {p for p in free if rng.randrange(2)}
        state=seed
        for _ in range(3): state=evolve(state)
        c={"time":3,"min_pop":max(0,len(state)-1),"max_pop":len(state)+1}
        if i%3==0: c["exact"]=list(state)
        else:
            c["live"]=list(sorted(state)[:1])
            c["dead"]=[(7,3)]
        spec=dict(fixed=list(fixed),free=list(free),checkpoints=[c])
        if i%4==0:
            spec["translations"]=[{"from":2,"to":1,"dx":rng.choice([-35,0,1,32]),"dy":0}]
        res=check(spec,None,"bitboard")
        count=search_general(spec,count_only=True,engine="bitboard")
        assert res["hits"]==count["hits"] and count["exhaustive"] and not count["solutions"]
    for dx in (-64,-32,32,64,10**60):
        check(dict(free=[(0,0),(1,0),(2,0),(0,1)],translations=[
            {"from":0,"to":1,"dx":dx,"dy":-10**50}]),None,"bitboard")
    q=dict(free=[(x,y) for x in [0,1,40,41] for y in range(2)]+[(999,999)],
           checkpoints=[dict(time=1,live=[(0,0),(40,0)])])
    solved=check(q,None)
    assert solved["engine"]=="causal-factors" and solved["factors"]==2
    assert search_general(q,count_only=True)["hits"]==solved["hits"]
    q["checkpoints"].append(dict(time=1,dead=[(0,0)]))
    assert check(q,None)["hits"]==0
    q=dict(free=[(i,-i) for i in range(96)],checkpoints=[dict(time=0,min_pop=5,max_pop=5)])
    assert search_general(q,count_only=True)["hits"]==math.comb(96,5)
    print("Passed native word-boundary, whole-plane translation, analytic cardinality, causal factor and count-only checks.")


def prepared_checks():
    from copy import deepcopy
    from general.local_service import LocalCounterService
    from general.prepared import prepare_general
    spec=json.loads(Path(__file__).with_name("multitime_glider.json").read_text())
    plan=prepare_general(spec)
    assert plan.checkpoints==(1,3)
    for lo,hi in ((0,0),(4,6),(7,9),(1,10)):
        modified=deepcopy(spec)
        modified["checkpoints"][2].update(min_pop=lo,max_pop=hi)
        assert plan.count((1,lo,hi))==search_general(modified,count_only=True)["hits"]
    # Vary a single live/dead output over every assignment of two disjoint
    # groups including fixed centers, unknown centers and distant ignored bits.
    for fixed_center in ((0,0),(28,0)):
        fixed=[fixed_center,(1,1),(-1,0),(28,-1)]
        free=[(0,1),(1,0),(28,1),(29,0),(1999,2)]
        free.append((28,0) if fixed_center==(0,0) else (0,0))
        sites=[(0,0),(28,0)]
        spec=dict(fixed=fixed,free=free,checkpoints=[dict(time=1,live=sites)])
        plan=prepare_general(spec)
        batch=plan.batch(4)
        with LocalCounterService(spec) as service:
            for mask in range(4):
                changed=dict(spec,checkpoints=[dict(time=1,live=[p for i,p in enumerate(sites) if mask>>i&1],
                                                    dead=[p for i,p in enumerate(sites) if not mask>>i&1])])
                reference=check(changed,None)["hits"]
                assert service.count(mask)==plan.count(mask)==reference
                batch.templates[mask]=mask
        batch.run()
        assert [batch.value(i) for i in range(4)]==[plan.count(i) for i in range(4)]
        batch.templates[0]=16
        try:
            batch.run()
        except RuntimeError:
            pass
        else:
            raise AssertionError("out-of-range batch mask accepted")
        try:
            service.count(1)
        except RuntimeError:
            pass
        else:
            raise AssertionError("closed service accepted work")
    print("Passed dynamic prepared count, local binary service and independent full-seed comparisons.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--solver")
    p.add_argument("--native-checks",action="store_true")
    p.add_argument("--prepared-checks",action="store_true")
    args=p.parse_args()
    main(args.solver)
    if args.native_checks: native_checks()
    if args.prepared_checks: prepared_checks()
