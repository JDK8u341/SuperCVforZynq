"""Compile rule-independent requirements for labeled seeds in small square boxes."""
import argparse
from collections import defaultdict
from pathlib import Path

from transfer.rules import class_ids, rule_bits

LANES = 16
MODES = ((3,1),(3,2),(4,1))


def flip_mask(rule):
    bits = rule_bits(rule)
    if bits&1:
        raise ValueError("B0 requires a changing exterior")
    return bits ^ (((1<<51)-1)<<51)


def orbit(seed, n):
    pts = [(x,y) for y in range(n) for x in range(n) if seed>>(y*n+x)&1]
    images = set()
    for _ in range(4):
        for reflect in (False,True):
            images.add(sum(1<<((n-1-x if reflect else x)+n*y) for x,y in pts))
        pts = [(n-1-y,x) for x,y in pts]
    return images


def neighborhoods(seed,n):
    """The halo must stay dead. Each interior cell can either flip or stay."""
    inside = []
    halo = 0
    ids = class_ids()
    for y in range(-1,n+1):
        for x in range(-1,n+1):
            m = sum(1<<(4+dx+3*dy) for dx in (-1,0,1) for dy in (-1,0,1)
                    if 0<=x+dx<n and 0<=y+dy<n and seed>>((y+dy)*n+x+dx)&1)
            bit = 1 << ids[m]
            if 0<=x<n and 0<=y<n:
                inside.append(bit)
            else:
                halo |= bit
    return inside,halo


def requirements(parts, change):
    bits,still = parts
    flips = 0
    for i,bit in enumerate(bits):
        if change >> i & 1:
            flips |= bit
        else:
            still |= bit
    return still,flips


def signatures(n,period):
    if (n,period) not in MODES:
        raise ValueError("unsupported signature box or period")
    entries = defaultdict(lambda:[0,0])
    limit = 1<<(n*n)
    parts = [neighborhoods(s,n) for s in range(limit)] if period==2 else None
    seen = set()
    for a in range(1,limit):
        if a in seen:
            continue
        images = orbit(a,n)
        seen.update(images)
        a_parts = parts[a] if parts else neighborhoods(a,n)
        for b in (range(1,limit) if period==2 else (a,)):
            if period==2 and a==b:
                continue
            same,flip = requirements(a_parts,a^b)
            if period==2 and not same&flip:
                same_b,flip_b = requirements(parts[b],a^b)
                same |= same_b
                flip |= flip_b
            if not same&flip:
                weights = entries[same,flip]
                weights[0] += len(images)
                if not a&b:
                    weights[1] += len(images)
    return [(same,flip,w,s) for (same,flip),(w,s) in sorted(entries.items())]


def image():
    words = []
    ranges = []
    for n,p in MODES:
        rows = signatures(n,p)
        begin = len(words)//LANES
        for same,flip,weight,statorless in rows:
            assert max(weight,statorless)<65536
            words.append(same | flip<<102 | weight<<204 | statorless<<220)
        words.extend([0]*(-len(words)%LANES))
        ranges.append((begin,len(words)//LANES-begin))
    return words,ranges


def generate(directory):
    directory.mkdir(parents=True,exist_ok=True)
    words,ranges = image()
    # Constant ROMs are split by lane so all sixteen comparisons issue together.
    with (directory/"signature_rom.v").open("w") as out:
        out.write("module signature_rom(input clk,input [8:0] addr,output [3775:0] word);\n")
        for lane in range(LANES):
            out.write(f'(* rom_style="block" *) reg [235:0] rom{lane}[0:511];\n')
            out.write(f'reg [235:0] q{lane}; assign word[{236*lane}+:236]=q{lane};\n')
            out.write(f'always @(posedge clk) q{lane}<=rom{lane}[addr];\ninitial begin\n')
            for i,w in enumerate(words[lane::LANES]):
                out.write(f"rom{lane}[{i}]=236'h{w:x};\n")
            out.write("end\n")
        out.write("endmodule\n")
    with (directory/"signature_ranges.vh").open("w") as out:
        for mode,(base,length) in enumerate(ranges):
            out.write(f"`define SIG_BASE_{mode} 9'd{base}\n`define SIG_LEN_{mode} 9'd{length}\n")
    if len(words)>512*LANES:
        raise ValueError("signature ROM exceeds address space")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    generate(parser.parse_args().directory)
