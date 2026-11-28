"""Generate a D4 orbit lane and its AXI shell from the shared Life logic."""
from pathlib import Path
import sys
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
from geometry import classes, FREE, RING, transform


def generate(out):
    out.mkdir(parents=True,exist_ok=True)
    source=here.parents[1]/"long_search"
    top=(source/"long_search.v").read_text()
    if top.count("32'h4c4e4731")!=1: raise ValueError("unknown AXI identity")
    (out/"long_search.v").write_text(top.replace("32'h4c4e4731","32'h44344f31"))
    lane=(here/"lane.v.in").read_text()
    cases=[f"6'd{i}: geometry=16'h{mask:02x}{ring:02x};" for i,(ring,mask) in enumerate(classes())]
    wires=[f"assign seed0[{pos}]=geometry[{k}];" for k,pos in enumerate(RING)]
    wires += [f"assign seed0[{pos}]=free_bits[{k}];" for k,pos in enumerate(FREE)]
    for g in range(8):
        for pos in range(25): wires.append(f"assign images[{g}][{transform(pos,g)}]=seed0[{pos}];")
    # Reuse the production, tested B3/S23 bit-parallel Boolean arithmetic.
    parent=(source/"long_lane.v").read_text()
    begin=parent.index("        assign parity[r+1]")
    end=parent.index("        for(c=0;c<14",begin)
    logic=parent[begin:end].replace("[13:0]","[14:0]").replace("future[14*r+:14]","future[15*r+:15]")
    for token,data in (("@GEOMETRY@",cases),("@WIRES@",wires),("@EVOLVE@",[logic])):
        if lane.count(token)!=1: raise ValueError(token)
        lane=lane.replace(token,"\n".join(data))
    (out/"long_lane.v").write_text(lane)
    with (out/"class_table.h").open("w") as f:
        print("static const unsigned char groups[43][2]={",file=f)
        for v,m in classes():print("{%d,%d},"% (v,m),file=f)
        print("};",file=f)
        for name,positions in (("free_pos",FREE),("ring_pos",RING)):
            print("static const unsigned char %s[]={%s};"%(name,",".join(map(str,positions))),file=f)


if __name__=="__main__":generate(Path(sys.argv[1]))
