`include "params.vh"
module p4_core(input clk,input resetn,input start,input h5,input [2:0] pop,input [1:0] target,
               input [4:0] read_lane,input [5:0] read_index,output busy,output reg done,
               output reg [31:0] count,output reg [63:0] id_sum,output reg [31:0] cycles,
               output [31:0] lane_count,output [31:0] found_id,output reg [31:0] reps);
    localparam L=`P4_LANES, B=$clog2(L);
    localparam IDLE=0,PREP=1,RUN=2,DRAIN=3,REDUCE=4;
    reg [2:0] state;
    reg [6:0] index;
    reg [4:0] drain, reduce_pos;
    reg [17:0] remaining;
    reg [15:0] addr;
    wire [7:0] prefix;
    wire [3:0] orientation,weight;
    p4_descriptor descriptor(index,prefix,orientation,weight);
    wire [15:0] first;
    wire [17:0] sparse_size;
    wire [3:0] residual_pop={1'b0,pop}-weight;
    p4_bounds bounds(h5,residual_pop,first,sparse_size);
    wire [17:0] group_size=pop==0?(h5?18'd131072:18'd4096):sparse_size;
    assign busy=state!=IDLE;

    wire [17*L-1:0] combo;
    p4_residual masks(clk,addr,combo);
    reg [7:0] prefix_d;
    reg [3:0] orientation_d;
    reg [15:0] addr_d;
    reg [L-1:0] valid_d;
    always @(posedge clk) begin prefix_d<=prefix; orientation_d<=orientation; addr_d<=addr; end
    reg [3:0] ori_pipe[0:7];
    integer i;
    always @(posedge clk) begin
        ori_pipe[0]<=orientation_d;
        for(i=1;i<8;i=i+1) ori_pipe[i]<=ori_pipe[i-1];
    end
    wire [31:0] lane_counts[0:L-1];
    wire [63:0] lane_sums[0:L-1];
    wire [24:0] lane_ids[0:L-1];
    assign lane_count=read_lane<L?lane_counts[read_lane[B-1:0]]:0;
    assign found_id=read_lane<L?lane_ids[read_lane[B-1:0]]:0;
    genvar l;
    generate for(l=0;l<L;l=l+1) begin: lanes
        localparam [B-1:0] lane=l;
        wire [16:0] direct={addr_d,lane};
        wire [16:0] residual=pop?combo[l*17+:17]:direct;
        wire [24:0] seed,tag;
        p4_layout layout(h5,prefix_d,residual,seed);
        wire [3:0] match;
        p4_evolve evolve(clk,seed,match,tag);
        reg [7:0] valid;
        always @(posedge clk) begin
            valid_d[l]<=resetn && state==RUN && remaining>l;
            valid<={valid[6:0],valid_d[l]};
        end
        // In a finite nonempty pattern two different translations cannot both
        // equal the next state. Thus at most one reflected ID exits a pipeline.
        wire [3:0] mask;
        genvar g;
        for(g=0;g<4;g=g+1) begin: directions
            assign mask[g]=match[g^target] && ori_pipe[7][g];
        end
        reg [24:0] raw;
        reg [1:0] flip;
        reg accept;
        always @(posedge clk) begin
            raw<=tag; flip<={|mask[3:2],mask[3]|mask[1]};
            accept<=valid[7] && (|tag) && (|mask);
        end
        wire [24:0] final_id;
        p4_flip remap(h5,flip,raw,final_id);
        reg [31:0] n;
        reg [63:0] sum;
        reg [24:0] ids[0:63];
        assign lane_counts[l]=n;
        assign lane_sums[l]=sum;
        assign lane_ids[l]=ids[read_index];
        always @(posedge clk) begin
            if (start || !resetn) begin n<=0; sum<=0; end
            else if (busy && accept) begin
                n<=n+1'b1; sum<=sum+final_id;
                if(n<64) ids[n[5:0]]<=final_id;
            end
        end
    end endgenerate

    task following;
        begin
            if(index==`P4_REPS-1) begin state<=DRAIN; drain<=16; end
            else begin index<=index+1'b1; state<=PREP; end
        end
    endtask
    always @(posedge clk) begin
        if(!resetn) begin
            state<=IDLE; index<=0; remaining<=0; addr<=0; cycles<=0; done<=0;
            count<=0; id_sum<=0; reps<=0; reduce_pos<=0; drain<=0;
        end else if(start && !busy) begin
            state<=PREP; index<=0; remaining<=0; cycles<=0; done<=0; reps<=0;
            count<=0; id_sum<=0;
        end else begin
            if(busy) cycles<=cycles+1'b1;
            case(state)
                PREP: if(group_size==0) following(); else begin
                    addr<=pop==0?0:first; remaining<=group_size; state<=RUN;
                    reps<=reps+group_size;
                end
                RUN: if(remaining<=L) following(); else begin remaining<=remaining-L; addr<=addr+1'b1; end
                DRAIN: if(drain!=0) drain<=drain-1'b1; else begin reduce_pos<=0; state<=REDUCE; end
                REDUCE: begin
                    count<=count+lane_counts[reduce_pos[B-1:0]];
                    id_sum<=id_sum+lane_sums[reduce_pos[B-1:0]];
                    if(reduce_pos==L-1) begin state<=IDLE; done<=1; end
                    else reduce_pos<=reduce_pos+1'b1;
                end
            endcase
        end
    end
endmodule
