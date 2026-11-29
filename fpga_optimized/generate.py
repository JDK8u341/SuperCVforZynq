"""Generate the local Life transition circuit and domain-only enumeration memories."""
import argparse
import itertools
from pathlib import Path


def rev4(x):
    return int(f"{x:04b}"[::-1], 2)


def orbit(value):
    a, b = value & 15, value >> 4
    return [a+16*b, rev4(a)+16*rev4(b), b+16*a, rev4(b)+16*rev4(a)]


def emit_domain(out, lanes):
    reps = []
    for n in range(256):
        images = orbit(n)
        if n == min(images):
            mask = sum(1 << j for j, img in enumerate(images) if img not in images[:j])
            reps.append((n, mask, n.bit_count()))

    # A word supplies one residual subset per pipeline. Pad each population
    # class to a whole issue group. The ROM has no evolution or query answers.
    res = [[] for _ in range(lanes)]
    bounds = {}
    for h in (4, 5):
        free = 5*h-8
        for k in range(6):
            vals = [sum(1<<i for i in c) for c in itertools.combinations(range(free), k)]
            start = len(res[0])
            for i in range(0, len(vals), lanes):
                for l in range(lanes):
                    res[l].append(vals[i+l] if i+l < len(vals) else 0)
            bounds[h,k] = start, len(vals)
    for l, values in enumerate(res):
        (out/f"p4_res{l}.mem").write_text("".join(f"{x:05x}\n" for x in values))

    # Descriptor depends on quotient prefix, desired starting population and height.
    # Generate two small LUTs, keeping the population-independent orbit ROM separate.
    txt = ["module p4_descriptor(input [6:0] index, output reg [7:0] prefix,",
           "output reg [3:0] orientation, output reg [3:0] weight);",
           "always @* case(index)"]
    for j, (v, m, w) in enumerate(reps):
        txt.append(f"7'd{j}: {{prefix,orientation,weight}}=16'h{v:02x}{m:x}{w:x};")
    txt += ["default: {prefix,orientation,weight}=0; endcase endmodule",
            "module p4_bounds(input h5,input [3:0] k,output reg [15:0] first,",
            "output reg [17:0] n); always @* case({h5,k})"]
    for (h,k),(first,n) in bounds.items():
        txt.append(f"5'd{(h-4)*16+k}: {{first,n}}={{16'd{first},18'd{n}}};")
    txt += ["default: {first,n}=0; endcase endmodule"]
    (out/"domain.v").write_text("\n".join(txt)+"\n")
    (out/"params.vh").write_text(f"`define P4_REPS {len(reps)}\n`define P4_LANES {lanes}\n")

    txt = ["module p4_residual(input clk, input [15:0] addr,",
           f"output wire [{17*lanes-1}:0] residual);"]
    for l in range(lanes):
        txt += [f'(* rom_style="block" *) reg [16:0] mem{l} [0:{len(res[l])-1}];',
                f'initial $readmemh("p4_res{l}.mem",mem{l});',
                f"reg [16:0] q{l}; always @(posedge clk) q{l}<=mem{l}[addr];",
                f"assign residual[{l*17}+:17]=q{l};"]
    txt.append("endmodule")
    (out/"residual.v").write_text("\n".join(txt)+"\n")


def emit_lane(out):
    # Use the same maximal 5x5 influence cone for either supported height.
    cells = {(x,y):f"seed[{x+5*y}]" for y in range(5) for x in range(5)}
    text = ["module p4_evolve(input clk,input [24:0] seed,output [3:0] match_bits,output [24:0] found_seed);"]
    text.append("reg [24:0] tag[0:7]; integer j; always @(posedge clk) begin "
                "tag[0]<=seed; for(j=1;j<8;j=j+1) tag[j]<=tag[j-1]; end")
    for g in range(4):
        def at(x,y):
            return cells.get((x,y),"1'b0")
        potential = set((x+i,y+j) for x,y in cells for i,j in itertools.product((-1,0,1),repeat=2))
        potential = {(x,y) for x,y in potential
                     if sum((x+i,y+j) in cells for i,j in itertools.product((-1,0,1),repeat=2)
                            if i or j) >= (2 if (x,y) in cells else 3)}
        horizontal = {}
        def horiz(x,y):
            if (x,y) not in horizontal:
                a,b,c = [at(x+i,y) for i in (-1,0,1)]
                if a==b==c=="1'b0":
                    horizontal[x,y] = ("1'b0","1'b0")
                else:
                    p=f"p{g}_{len(horizontal)}"
                    q=f"q{g}_{len(horizontal)}"
                    text.append(f"reg {p},{q}; always @(posedge clk) begin {p}<={a}^{b}^{c};"
                                f"{q}<=({a}&{b})|({a}&{c})|({b}&{c}); end")
                    horizontal[x,y] = (p,q)
            return horizontal[x,y]
        new = {}
        for x,y in sorted(potential):
            triples = [horiz(x,y+k) for k in (-1,0,1)]
            a,b,c = [v[0] for v in triples]
            d,e,f = [v[1] for v in triples]
            n=f"c{g}_{len(new)}"
            # All three horizontal triples include the middle. A dead cell
            # needs a total of 3; a live cell needs a total of 3 or 4.
            text += [f"reg {n}_z; always @(posedge clk) {n}_z<={at(x,y)};",
                     f"wire {n}_p={a}^{b}^{c}, {n}_c=({a}&{b})|({b}&{c})|({a}&{c});",
                     f"wire {n}_q={d}^{e}^{f}, {n}_d=({d}&{e})|({e}&{f})|({d}&{f});",
                     f"reg {n}; always @(posedge clk) {n}<=({n}_p & ~{n}_d & ({n}_q^{n}_c)) | "
                     f"({n}_z & ~{n}_p & (({n}_d & ~{n}_q & ~{n}_c)|(~{n}_d & {n}_q & {n}_c)));"]
            new[x,y]=n
        cells = new
    for direction,(dx,dy) in enumerate(((1,1),(-1,1),(1,-1),(-1,-1))):
        tests=[]
        for (x,y),v in cells.items():
            ax,ay=x-dx,y-dy
            tests.append(f"({v}^tag[7][{ax+ay*5}])" if 0<=ax<5 and 0<=ay<5 else v)
        text.append(f"assign match_bits[{direction}]=~(|{{"+",".join(tests)+"});")
    text.extend(["assign found_seed=tag[7];", "endmodule"])
    (out/"evolve.v").write_text("\n".join(text)+"\n")


def emit_layout(out):
    text=["module p4_layout(input h5,input [7:0] prefix,input [16:0] residual,output [24:0] seed);"]
    for h in (4,5):
        ori = [(x,y) for y in (0,h-1) for x in (0,1,3,4)]
        free = [i for i in range(h*5) if (i%5,i//5) not in ori]
        vals = []
        for i in range(25):
            if i>=h*5: vals.append("1'b0")
            elif i in free: vals.append(f"residual[{free.index(i)}]")
            else: vals.append(f"prefix[{ori.index((i%5,i//5))}]")
        text.append(f"wire [24:0] seed{h}={{"+",".join(reversed(vals))+"};")
    text.extend(["assign seed=h5?seed5:seed4;", "endmodule",
                 "module p4_flip(input h5,input [1:0] flip,input [24:0] seed,output [24:0] out);"])
    for h in (4,5):
        for g in range(4):
            fields = [f"seed[{(4-x if g&1 else x) + 5*(h-1-y if g&2 else y)}]"
                      if y<h else "1'b0" for y in range(5) for x in range(5)]
            text.append(f"wire [24:0] f{h}_{g}={{"+",".join(reversed(fields))+"};")
        text.append(f"wire [24:0] f{h}=flip[1]?(flip[0]?f{h}_3:f{h}_2):(flip[0]?f{h}_1:f{h}_0);")
    text.extend(["assign out=h5?f5:f4;","endmodule"])
    (out/"layout.v").write_text("\n".join(text)+"\n")


if __name__ == "__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    ap.add_argument("--lanes",type=int,choices=[4,8,16,32],default=32)
    ap.add_argument("--legacy",action="store_true",help="build the reflection-only stream")
    args=ap.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    if args.legacy:
        emit_domain(args.output,args.lanes)
        stream_files=["domain.v","residual.v"]
        core="core.v"
    else:
        if __package__:
            from .sieve import generate
        else:
            from sieve import generate
        generate(args.output,args.lanes)
        (args.output/"params.vh").write_text(f"`define P4_LANES {args.lanes}\n")
        stream_files=["stream.v"]
        core="sieve_core.v"
    emit_lane(args.output)
    emit_layout(args.output)
    here=Path(__file__).resolve().parent
    whole=[(args.output/"params.vh").read_text()]
    for name in stream_files+["layout.v","evolve.v"]:
        part=(args.output/name).read_text()
        part=part.replace('$readmemh("p4_', '$readmemh("'+args.output.resolve().as_posix()+'/p4_')
        whole.append(part)
    whole.extend([(here/core).read_text().replace('`include "params.vh"',''), (here/"p4_search.v").read_text()])
    (args.output/"design.v").write_text("\n".join(whole))
