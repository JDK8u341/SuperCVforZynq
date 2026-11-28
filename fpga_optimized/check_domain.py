"""Independently check coverage/multiplicity of both benchmark enumeration plans."""
from itertools import combinations
from math import comb
from fpga_optimized.generate import orbit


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
    assert check(4,0)==(311296,1048576)
    assert check(5,5)==(20040,53130)
    print("Both raw candidate domains are covered exactly once.")
