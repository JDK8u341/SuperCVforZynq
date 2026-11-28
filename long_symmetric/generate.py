"""Build the orbit-lane variant from the production Life lane and its AXI shell."""
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
source = here.parent / "long_search"


def replace(text, before, after):
    if text.count(before) != 1:
        raise RuntimeError(f"unexpected parent RTL at {before!r}")
    return text.replace(before, after)


def generate(output):
    output.mkdir(parents=True, exist_ok=True)
    top = (source/"long_search.v").read_text()
    top = replace(top, "32'h4c4e4731", "32'h53594d32")  # SYM2
    (output/"long_search.v").write_text(top)
    lane = (source/"long_lane.v").read_text()
    lane = replace(lane,"parameter LANE=0, LANES=24", "parameter LANE=0, LANES=32, LAST_TRIANGLE=1023")
    lane = replace(lane, "output reg [25:0] seed", "output wire [25:0] seed")
    start = lane.index("    task advance_seed;")
    end = lane.index("    endtask",start)+len("    endtask")
    lane = lane[:start] + (here/"orbit.vh").read_text() + lane[end:]
    # P2 containing a three-cell state has three cells in both phases.
    # check.py verifies every live three-cell neighborhood independently.
    lane = replace(lane, "(generation[0]==horizon[0]) ? tile : previous", "tile")
    lane = replace(lane, "    reg [16:0] generation;",
                   "    reg [16:0] generation;\n    (* DONT_TOUCH = \"true\" *) reg [16:0] deadline;")
    lane = replace(lane, "seed<=LANE; hits<=0; sum<=0; done<=(LANE>=limit);",
                   "upper_id<=0; lower_id<=0; deadline<={1'b0,horizon}+17'd2; "
                   "hits<=0; sum<=0; done<=(limit==0);")
    lane = replace(lane,"generation=={1'b0,horizon}+17'd2","generation==deadline")
    lane = replace(lane,"tile<=initial_tile; touched<=0; generation<=0; state<=RUN;",
                   """if(weight==0) advance_seed();
                    else begin
                        tile<=initial_tile; touched<=0; generation<=0; state<=RUN;
                        orbit_weight<=weight;
                        orbit_sum<=({1'b0,(include_primary ? primary_id : 25'b0)}
                                   +{1'b0,(include_mirror ? mirror_id : 25'b0)});
                    end""")
    # The largest possible sum for one lane is bounded by
    # 2 * 524800 * (2^25-1) < 2^46; avoid a needless 64-bit carry chain.
    lane = replace(lane,"hits<=hits+1'b1; sum<=sum+seed;",
                   "hits<=hits+orbit_weight; sum<={18'b0,(sum[45:0]+{20'b0,orbit_sum})};")
    lane = replace(lane,"if(capture) begin paused<=1; state<=HOLD; end",
                   "if(capture) begin paused<=1; show_second<=0; state<=HOLD; end")
    lane = replace(lane,"HOLD: if(ack) begin paused<=0; advance_seed(); end",
                   """HOLD: if(ack) begin
                    if(!show_second && orbit_weight==2) show_second<=1;
                    else begin paused<=0; advance_seed(); end
                end""")
    (output/"long_lane.v").write_text(lane)


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
