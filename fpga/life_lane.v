// Empty guard-ring invariant: only the central 14x14 cells need storage.
// A next-generation birth on the empty ring requires a three-cell run
// on an adjacent interior side. Once a guarded candidate fails, it stays
// invalid and its future edge values need no further simulation.
module life_lane (
    input wire clk, load_tile, evolve, capture, sum_rows, qualify,
    input wire [24:0] seed,
    input wire [255:0] fixed_tile, must_live, must_dead,
    input wire [1:0] dx, dy,
    input wire [8:0] pop_min, pop_max,
    input wire check_reference, observe_early,
    output wire matched
);
    reg [255:0] tile, translated;
    localparam [255:0] EDGE = {16'hffff,{14{16'h8001}},16'hffff};
    reg touched_edge, feature_ok, mask_ok, returned_early;
    reg target_on_edge;
    wire at_reference = (tile==translated) && !target_on_edge;
    wire [255:0] next_tile;
    wire [255:0] seed_tile;
    wire [15:0] north = tile[16+:16], south = tile[224+:16];
    wire [15:0] west_side, east_side;
    function three_consecutive;
        input [15:0] bits;
        begin three_consecutive = |(bits & (bits>>1) & (bits>>2)); end
    endfunction
    wire next_on_edge = three_consecutive(north) || three_consecutive(south)
                     || three_consecutive(west_side) || three_consecutive(east_side);
    wire [15:0] horizontal [0:15];
    wire [15:0] h_parity [0:17];
    wire [15:0] h_carry [0:17];
    reg [4:0] row_count [0:15];
    reg [6:0] quartet_count [0:3];
    wire [8:0] population = {2'b0,quartet_count[0]} + {2'b0,quartet_count[1]}
                          + {2'b0,quartet_count[2]} + {2'b0,quartet_count[3]};
    assign h_parity[0] = 0;
    assign h_parity[17] = 0;
    assign h_carry[0] = 0;
    assign h_carry[17] = 0;

    function [2:0] pop4;
        input [3:0] bits;
        begin
            pop4 = {2'b0,bits[0]} + {2'b0,bits[1]}
                 + {2'b0,bits[2]} + {2'b0,bits[3]};
        end
    endfunction

    genvar y,x,q;
    generate for (y=0; y<16; y=y+1) begin: row
        wire [15:0] center = tile[y*16+:16];
        wire [15:0] west = center << 1;
        wire [15:0] east = center >> 1;
        assign h_parity[y+1] = west ^ center ^ east;
        assign h_carry[y+1] = (west & center) | (west & east) | (center & east);
        wire [15:0] a = h_parity[y], b = h_parity[y+1], c = h_parity[y+2];
        wire [15:0] d = h_carry[y], e = h_carry[y+1], f = h_carry[y+2];
        wire [15:0] low_bit = a ^ b ^ c;
        wire [15:0] low_carry = (a & b) | (a & c) | (b & c);
        wire [15:0] high_bit = d ^ e ^ f;
        wire [15:0] high_carry = (d & e) | (d & f) | (e & f);
        // The center is included. B3/S23 becomes total==3 or live && total==4.
        wire [15:0] count3 = low_bit & ~high_carry & (high_bit ^ low_carry);
        wire [15:0] count4 = ~low_bit & ((high_carry & ~high_bit & ~low_carry)
                                      | (~high_carry & high_bit & low_carry));
        assign next_tile[y*16+:16] = count3 | (center & count4);
        assign west_side[y] = center[1];
        assign east_side[y] = center[14];
        assign horizontal[y] = dx==2'b11 ? center>>1 : dx==1 ? center<<1 : center;
        wire [15:0] from_up, from_down;
        if (y==0) assign from_up=0; else assign from_up=horizontal[y-1];
        if (y==15) assign from_down=0; else assign from_down=horizontal[y+1];
        wire [15:0] shifted = dy==2'b11 ? from_down : dy==1 ? from_up : horizontal[y];
        always @(posedge clk) if (capture)
            translated[y*16+:16] <= shifted & ~EDGE[y*16+:16];
        always @(posedge clk) if (capture)
            row_count[y] <= {2'b0,pop4(center[3:0])} + {2'b0,pop4(center[7:4])}
                          + {2'b0,pop4(center[11:8])} + {2'b0,pop4(center[15:12])};
        for (x=0; x<16; x=x+1) begin: col
            if (x>=5 && x<10 && y>=5 && y<10)
                assign seed_tile[y*16+x]=seed[(y-5)*5+x-5];
            else assign seed_tile[y*16+x]=1'b0;
        end
    end
    for (q=0; q<4; q=q+1) begin: partial
        always @(posedge clk) if (sum_rows)
            quartet_count[q] <= {2'b0,row_count[q*4]} + {2'b0,row_count[q*4+1]}
                              + {2'b0,row_count[q*4+2]} + {2'b0,row_count[q*4+3]};
    end endgenerate

    always @(posedge clk) begin
        if (load_tile) begin
            tile <= (fixed_tile | seed_tile) & ~EDGE;
            touched_edge <= |(fixed_tile & EDGE);
        end else if (evolve) begin
            tile <= next_tile & ~EDGE;
            touched_edge <= touched_edge | next_on_edge;
        end
        if (capture) begin
            mask_ok <= ((tile & must_live)==must_live) && ((tile & must_dead)==0);
            target_on_edge <= (dx==3 && (|west_side)) || (dx==1 && (|east_side))
                           || (dy==3 && (|north)) || (dy==1 && (|south));
        end
        if (qualify)
            feature_ok <= mask_ok && population>=pop_min && population<=pop_max;
        if (capture) returned_early<=0;
        else if (observe_early) returned_early<=returned_early | at_reference;
    end
    assign matched = feature_ok && !touched_edge && !returned_early
                  && (!check_reference || at_reference);
endmodule
