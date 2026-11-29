`include "params.vh"
// One compact stream covers southeast motion. Reflect only successful seeds
// to recover the caller's requested direction and original numeric IDs.
module p4_core(input clk,input resetn,input start,input h5,input [2:0] pop,input [1:0] target,
               input [4:0] read_lane,input [5:0] read_index,output busy,output reg done,
               output reg [31:0] count,output reg [63:0] id_sum,output reg [31:0] cycles,
               output [31:0] lane_count,output [31:0] found_id,output reg [31:0] reps);
    localparam L=`P4_LANES, B=$clog2(L);
    localparam IDLE=0, ISSUE=1, DRAIN=2, REDUCE=3;
    reg [1:0] state;
    reg [23:0] address, remaining;
    wire [23:0] first, size;
    wire [25*L-1:0] seeds;
    p4_stream stream(clk,h5,pop,address,seeds,first,size);
    assign busy=state!=IDLE;

    reg [8:0] valid;
    always @(posedge clk)
        if (!resetn || start) valid<=0;
        else valid<={valid[7:0],state==ISSUE};

    wire [31:0] counts[0:L-1];
    wire [63:0] sums[0:L-1];
    wire [24:0] ids[0:L-1];
    genvar lane;
    generate for (lane=0;lane<L;lane=lane+1) begin: lanes
        wire [3:0] match;
        wire [24:0] tag, reflected;
        p4_evolve evolve(clk,seeds[25*lane+:25],match,tag);
        p4_flip remap(h5,target,tag,reflected);
        reg accept;
        reg [24:0] id;
        always @(posedge clk) begin
            // Sparse last-word padding and the empty initial state are both zero.
            accept<=valid[8] && match[0] && (|tag);
            id<=reflected;
        end
        reg [31:0] n;
        reg [63:0] sum;
        reg [24:0] witness[0:63];
        always @(posedge clk) begin
            if (start || !resetn) begin n<=0; sum<=0; end
            else if (busy && accept) begin
                n<=n+1'b1;
                sum<=sum+id;
                if (n<64) witness[n[5:0]]<=id;
            end
        end
        assign counts[lane]=n, sums[lane]=sum, ids[lane]=witness[read_index];
    end endgenerate
    assign lane_count=read_lane<L ? counts[read_lane[B-1:0]] : 0;
    assign found_id=read_lane<L ? ids[read_lane[B-1:0]] : 0;
    reg [3:0] drain;
    reg [B-1:0] pos;
    always @(posedge clk) begin
        if (!resetn) begin
            state<=IDLE; done<=0; count<=0; id_sum<=0; cycles<=0; reps<=0;
            address<=0; remaining<=0; drain<=0; pos<=0;
        end else if (start && !busy) begin
            count<=0; id_sum<=0; cycles<=0; reps<=size;
            address<=first; remaining<=size; done<=size==0; pos<=0;
            state<=size==0 ? IDLE : ISSUE;
        end else begin
            if (busy) cycles<=cycles+1'b1;
            case (state)
                ISSUE: if (remaining<=L) begin state<=DRAIN; drain<=10; end
                       else begin remaining<=remaining-L; address<=address+1'b1; end
                DRAIN: if (drain!=0) drain<=drain-1'b1; else state<=REDUCE;
                REDUCE: begin
                    count<=count+counts[pos]; id_sum<=id_sum+sums[pos]; pos<=pos+1'b1;
                    if (pos==L-1) begin state<=IDLE; done<=1; end
                end
            endcase
        end
    end
endmodule
