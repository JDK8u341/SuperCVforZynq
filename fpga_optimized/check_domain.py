"""Independently check coverage/multiplicity of both benchmark enumeration plans."""
from itertools import combinations
from math import comb
from fpga_optimized.generate import orbit
from fpga_optimized.sieve import PITCH, advance_bounds, domains, subsets


def check_sieve():
    # All 3^9 partially specified neighborhoods, with every binary completion.
    from itertools import product
    from life_search import evolve
    positions = [1 << ((y+5)*PITCH + x+5) for y in range(3) for x in range(3)]
    center = positions[4]
    for ternary in product(range(3), repeat=9):
        on = sum(p for p,v in zip(positions,ternary) if v==1)
        unknown = sum(p for p,v in zip(positions,ternary) if v==2)
        low, high = advance_bounds(on,on|unknown)
        outcomes = set()
        sub = unknown
        while True:
            seed = on | sub
            count = (seed & ~center).bit_count()
            outcomes.add(count==3 or (count==2 and bool(seed & center)))
            if sub==0: break
            sub=(sub-1)&unknown
        assert bool(low & center)==all(outcomes) and bool(high & center)==any(outcomes)

    for h in (4,5):
        holes, prefixes = domains(h,5,sparse=True)
        tails = subsets(holes)
        candidates = [a|b for a in prefixes for b in tails if 1<=(a|b).bit_count()<=5]
        keep = set(candidates)
        assert len(keep)==len(candidates)
        # Independent full-plane replay, also for the candidates removed by the sieve.
        for k in range(1,6):
            for positions_in_seed in combinations(range(5*h),k):
                seed = {(i%5,i//5) for i in positions_in_seed}
                state = seed
                for _ in range(4): state=evolve(state)
                if state=={(x+1,y+1) for x,y in seed}:
                    assert sum(1<<i for i in positions_in_seed) in keep
    print("All ternary neighborhoods and all 1..5-cell domains passed.")


def check(height,weight):
    ori=[(x,y) for y in (0,height-1) for x in (0,1,3,4)]
    prefix_positions=[x+5*y for x,y in ori]
    other=[i for i in range(height*5) if i not in prefix_positions]
    # Prior DSP hits cannot validate the multiplicity of nonmatching candidates.
    # Count every orbit image here in the raw ID space.
    seen=bytearray(1<<(5*height))
    expected=comb(5*height,weight) if weight else len(seen)
    count=representatives=0
    for prefix in range(256):
        images=orbit(prefix)
        if prefix!=min(images):
            continue
        orientations=[k for k,img in enumerate(images) if img not in images[:k]]
        fixed=sum(1<<pos for bit,pos in enumerate(prefix_positions) if prefix>>bit&1)
        if weight:
            k=weight-prefix.bit_count()
            if k<0:
                continue
            subsets=combinations(other,k)
        else:
            subsets=([pos for j,pos in enumerate(other) if value>>j&1] for value in range(1<<len(other)))
        # Build expansion by reflected bit indices rather than the RTL unpacker.
        maps=[[1<<((4-i%5 if g&1 else i%5) + 5*(height-1-i//5 if g&2 else i//5))
               for i in range(height*5)] for g in orientations]
        fixed_ids=[sum(m[i] for i in prefix_positions if fixed>>i&1) for m in maps]
        for subset in subsets:
            representatives+=1
            for base,bits in zip(fixed_ids,maps):
                value=base+sum(bits[i] for i in subset)
                if seen[value]:
                    raise AssertionError(f"duplicate orbit representative expansion {value}")
                seen[value]=1
                count+=1
    assert sum(seen)==expected==count
    return representatives,count


if __name__=="__main__":
    check_sieve()
    assert check(4,0)==(311296,1048576)
    assert check(5,5)==(20040,53130)
    print("Both raw candidate domains are covered exactly once.")
