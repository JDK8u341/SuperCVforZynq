// A tile evolves all 256 cells on each enabled clock.  Horizontal 3-cell
// counts are shared by the three vertically adjacent output rows.
module life_lane_full (
    input wire clk, load_tile, evolve, capture, sum_rows, qualify,
    input wire [24:0] seed,
    input wire [255:0] fixed_tile, must_live, must_dead,
    input wire [1:0] dx, dy,
    input wire [8:0] pop_min, pop_max,
    input wire check_reference, observe_early,
    output wire matched
);
    reg [255:0] tile, translated;
    reg touched_edge, feature_ok, mask_ok, returned_early;
    wire at_reference = (tile==translated);
    wire [255:0] next_tile;
    wire [255:0] seed_tile;
    wire [15:0] edge_by_row;
    wire edge_now = |edge_by_row;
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
        assign edge_by_row[y] = (y==0 || y==15) ? |center : center[0] | center[15];
        assign horizontal[y] = dx==2'b11 ? center>>1 : dx==1 ? center<<1 : center;
        wire [15:0] from_up, from_down;
        if (y==0) assign from_up=0; else assign from_up=horizontal[y-1];
        if (y==15) assign from_down=0; else assign from_down=horizontal[y+1];
        always @(posedge clk) if (capture)
            translated[y*16+:16] <= dy==2'b11 ? from_down : dy==1 ? from_up : horizontal[y];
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
            tile <= fixed_tile | seed_tile;
            touched_edge <= 0;
        end else if (evolve) begin
            tile <= next_tile;
            touched_edge <= touched_edge | edge_now;
        end
        if (capture)
            mask_ok <= ((tile & must_live)==must_live) && ((tile & must_dead)==0);
        if (qualify)
            feature_ok <= mask_ok && population>=pop_min && population<=pop_max;
        if (capture) returned_early<=0;
        else if (observe_early) returned_early<=returned_early | at_reference;
    end
    assign matched = feature_ok && !touched_edge && !edge_now && !returned_early
                  && (!check_reference || at_reference);
endmodule
