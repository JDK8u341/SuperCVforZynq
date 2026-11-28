// A lane keeps its next candidate locally. Early exits immediately free it.
module long_lane #(parameter LANE=0, LANES=24) (
    input wire clk, reset, start, abort_run, capture, ack,
    input wire [25:0] limit, input wire [15:0] horizon,
    output reg done, paused, output reg [25:0] seed, output reg [31:0] hits,
    output reg [63:0] sum
);
    reg [195:0] tile, previous;
    wire [195:0] future;
    wire [195:0] initial_tile;
    wire [13:0] parity [0:15], carry [0:15];
    assign parity[0]=0, parity[15]=0, carry[0]=0, carry[15]=0;
    wire [13:0] west_side, east_side;
    genvar r,c;
    generate for(r=0;r<14;r=r+1) begin: rows
        wire [13:0] row=tile[14*r+:14], left=row<<1, right=row>>1;
        assign west_side[r]=row[0], east_side[r]=row[13];
        assign parity[r+1]=left^right^row;
        assign carry[r+1]=(left&right)|(row&(left|right));
        wire [13:0] a=parity[r], b=parity[r+1], d=parity[r+2];
        wire [13:0] e=carry[r], f=carry[r+1], g=carry[r+2];
        wire [13:0] lo=a^b^d, lc=(a&b)|(d&(a|b));
        wire [13:0] hi=e^f^g, hc=(e&f)|(g&(e|f));
        assign future[14*r+:14]=(lo & ~hc & (hi^lc)) |
                    (row & ~lo & ((hc & ~hi & ~lc)|(~hc & hi & lc)));
        for(c=0;c<14;c=c+1) begin: init_cell
            if (r>=4 && r<9 && c>=4 && c<9)
                assign initial_tile[14*r+c]=seed[5*(r-4)+c-4];
            else assign initial_tile[14*r+c]=1'b0;
        end
    end endgenerate
    function triple;
        input [13:0] row;
        begin triple=|(row & (row>>1) & (row>>2)); end
    endfunction
    // Given an initially dead outer ring, these are exactly the births on it.
    wire border=triple(tile[0+:14])|triple(tile[182+:14])|triple(west_side)|triple(east_side);
    reg [16:0] generation;
    reg [195:0] older;
    reg touched;
    // After one registered step, tile is generation g and previous is g-1.
    // A second history register proves a cycle without hashing.
    wire [195:0] delta=tile^previous;
    wire fixed_point=~|delta;
    wire two_back=(tile==older);
    reg [2:0] state;
    localparam LOAD=0, RUN=1, POP=2, HOLD=3, SUM=4, CHECK=5;
    wire [195:0] test_population=(generation[0]==horizon[0]) ? tile : previous;
    // The population is computed exactly through two registered levels.
    function [2:0] pop4;
        input [3:0] v;
        begin pop4={2'b0,v[0]}+{2'b0,v[1]}+{2'b0,v[2]}+{2'b0,v[3]}; end
    endfunction
    reg [3:0] chunk_count [0:16];
    wire [203:0] padded={8'b0,test_population};
    genvar k;
    generate for(k=0;k<17;k=k+1) begin: chunks
        always @(posedge clk) if(state==POP) chunk_count[k]<=pop4(padded[12*k+:4])
            +pop4(padded[12*k+4+:4])+pop4(padded[12*k+8+:4]);
    end endgenerate
    reg [5:0] block_count [0:3];
    generate for(k=0;k<4;k=k+1) begin: blocks
        always @(posedge clk) if(state==SUM) block_count[k]<=chunk_count[4*k]+chunk_count[4*k+1]+
                  chunk_count[4*k+2]+chunk_count[4*k+3]+(k==3 ? chunk_count[16] : 4'b0);
    end endgenerate
    wire [7:0] total=block_count[0]+block_count[1]+block_count[2]+block_count[3];
    task advance_seed;
        begin
            seed<=seed+LANES;
            if(seed+LANES>=limit) done<=1;
            state<=LOAD;
        end
    endtask
    always @(posedge clk) begin
        if(reset || abort_run) begin done<=1; paused<=0; state<=LOAD; end
        else if(start) begin
            seed<=LANE; hits<=0; sum<=0; done<=(LANE>=limit); paused<=0; state<=LOAD;
        end else if(!done) begin
            case(state)
                LOAD: begin
                    tile<=initial_tile; touched<=0; generation<=0; state<=RUN;
                end
                RUN: begin
                    if(touched || (generation!=0 && fixed_point)) advance_seed();
                    else if(generation>=2 && two_back) begin
                        state<=POP;
                    end else if(generation=={1'b0,horizon}+17'd2) advance_seed();
                    else begin
                        previous<=tile; tile<=future; older<=previous;
                        touched<=border; generation<=generation+1'b1;
                    end
                end
                POP: state<=SUM;
                SUM: state<=CHECK;
                CHECK: begin
                    if(total==3) begin
                        hits<=hits+1'b1; sum<=sum+seed;
                        if(capture) begin paused<=1; state<=HOLD; end
                        else advance_seed();
                    end else advance_seed();
                end
                HOLD: if(ack) begin paused<=0; advance_seed(); end
            endcase
        end
    end
endmodule
