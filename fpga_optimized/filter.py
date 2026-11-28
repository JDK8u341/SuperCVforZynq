"""Lift a matching 5x5 tile to the original seed IDs for a masked query."""
from heapq import merge
from itertools import islice
from math import gcd

from life_search import MOD


def tile_bits(points):
    return sum(1 << ((y-5)*5 + x-5) for x,y in points if 5<=x<10 and 5<=y<10)


def below(end, one, free):
    """Count and sum aligned bit-cube values below an exclusive threshold."""
    cnt = total = prefix = 0
    for bit in range(25,-1,-1):
        b = 1 << bit
        if end & b:
            if not (one & b):
                low = free & (b-1)
                choices = 1 << bin(low).count("1")
                cnt += choices
                total += (prefix + (one & (b-1))) * choices + (low * choices)//2
            if not (one|free) & b:
                break
            prefix |= b
        elif one & b:
            break
    return cnt,total


def expand(rank, one, free):
    result = one
    while rank:
        bit=free & -free
        if rank & 1:
            result |= bit
        free -= bit
        rank >>= 1
    return result


def examples(first, stop, one, free, origin):
    for rank in range(first,stop):
        value=expand(rank,one,free)
        yield ((value-origin)%MOD,value)


def lift(q, patterns, limit):
    fixed=tile_bits(q.fixed)
    variable=q.seed_mask & ~fixed
    free=(MOD-1)^variable
    on,off=tile_bits(q.live),tile_bits(q.dead)
    if len(q.live)!=bin(on).count("1"):
        return 0,0,[]
    hits = summed = 0
    streams = []
    if q.stride==1:
        until=q.first+q.count
        intervals=[(q.first,min(until,MOD))]
        if until>MOD:
            intervals.append((0,until-MOD))
    else:
        d=gcd(q.stride,MOD)
        inv=pow(q.stride//d,-1,MOD//d)
    for pattern in patterns:
        if (not q.min_pop<=bin(pattern).count("1")<=q.max_pop or
                pattern&fixed!=fixed or pattern&~(fixed|variable) or pattern&on!=on or pattern&off):
            continue
        if q.stride!=1:
            # supports() restricts strided use to the one-to-one seed mapping.
            delta=(pattern-q.first)%MOD
            if delta%d:
                continue
            index=(delta//d*inv)%(MOD//d)
            if index<q.count:
                hits+=1
                summed+=pattern
                if limit:
                    streams.append(((index,pattern),))
            continue
        one=pattern&variable
        for lo,hi in intervals:
            lo_i,lo_sum=below(lo,one,free)
            hi_i,hi_sum=below(hi,one,free)
            hits+=hi_i-lo_i
            summed+=hi_sum-lo_sum
            if limit and hi_i>lo_i:
                streams.append(examples(lo_i,hi_i,one,free,q.first))
    return hits,summed,[seed for _,seed in islice(merge(*streams),limit)]
