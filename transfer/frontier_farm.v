// Independent DFS engines own disjoint temporal prefixes. A simultaneous hit
// remains pending in its lane until the caller has received every earlier hit.
module frontier_farm(input clk,resetn,start,input [31:0] config_word,budget,
    input [63:0] on_mask,off_mask,input rule_we,input [3:0] rule_addr,input [31:0] rule_data,
    output reg busy,done,fault,output reg [63:0] answer,output reg [31:0] cycles,output reg [1:0] outcome);
    localparam LANES=8;
    localparam IDLE=0,LAUNCH=1,WAITING=2,REPORT=3,READ_CYCLES=4;
    reg [2:0] state;
    reg [LANES-1:0] active,pending,live,go,started;
    reg resumable;
    wire [2:0] p=config_word[10:8];
    wire [2:0] prefix_cells=p==1 ? (config_word[3:0]<3 ? config_word[2:0] : 3) : 1;
    wire [LANES-1:0] enable=(p==1 ? (prefix_cells==1?8'h03:prefix_cells==2?8'h0f:8'hff) :
                                     p==2?8'h0f:8'hff);
    wire [LANES-1:0] lane_done,lane_fault;
    wire [1:0] lane_outcome[0:LANES-1];
    wire [63:0] lane_answer[0:LANES-1];
    wire [31:0] lane_cycles[0:LANES-1];
    // A 4-phase first symbol spans 16 possibilities. Use one bit of its
    // final phase as a second wave, retained across resumes.
    reg wave;
    wire [LANES-1:0] finished=lane_done&active;
    wire [LANES-1:0] hits,exhausted;
    reg request_yield;
    genvar i;
    generate for(i=0;i<LANES;i=i+1) begin: lane
        localparam [2:0] lane_id=i;
        wire [11:0] prefix=p==1 ? {3'b0,lane_id[2],3'b0,lane_id[1],3'b0,lane_id[0]} :
                                  {8'b0,(p==4 && wave),lane_id};
        wire [31:0] cfg={prefix,3'b0,started[i],1'b0,prefix_cells,config_word[11:0]};
        wire running;
        frontier_core core(clk,resetn,go[i],cfg,budget,on_mask,off_mask,rule_we,rule_addr,rule_data,
            running,lane_done[i],lane_fault[i],lane_answer[i],lane_cycles[i],lane_outcome[i],request_yield);
        assign hits[i]=finished[i] && lane_outcome[i]==1;
        assign exhausted[i]=finished[i] && lane_outcome[i]==0;
    end endgenerate
    reg [2:0] first;
    integer j;
    always @* begin
        first=0;
        for(j=LANES-1;j>=0;j=j-1) if(pending[j]) first=j;
    end
    reg [2:0] cycle_lane;
    always @(posedge clk) begin
        go<=0;
        if(!resetn)begin state<=IDLE;busy<=0;done<=0;fault<=0;resumable<=0;cycles<=0;end
        else case(state)
            IDLE: if(start)begin
                done<=0;fault<=0;busy<=1;cycles<=0;request_yield<=0;
                if(!config_word[16])begin
                    wave<=0;started<=0;live<=enable;active<=enable;pending<=0;state<=LAUNCH;resumable<=1;
                end else if(!resumable)begin busy<=0;done<=1;fault<=1;end
                else if(pending!=0)state<=REPORT;
                else begin active<=live;state<=LAUNCH;end
            end
            LAUNCH: if(active==0)begin
                if(p==4 && !wave)begin wave<=1;started<=0;active<=enable;live<=enable;end
                else begin outcome<=0;busy<=0;done<=1;resumable<=0;state<=IDLE;end
            end else begin go<=active;state<=WAITING;end
            WAITING: if(go==0 && (lane_done&active)==active)begin
                started<=started|active;
                live<=live&~exhausted;
                pending<=hits;cycle_lane<=0;
                if(|(lane_fault&active))begin fault<=1;busy<=0;done<=1;resumable<=0;state<=IDLE;end
                else state<=READ_CYCLES;
            end else if(go==0 && |hits)request_yield<=1;
            // Lanes stop before these reads. Reuse one comparator for eight
            // clocks at submission end, keeping statistics off the DFS path.
            READ_CYCLES:begin
                if(active[cycle_lane] && lane_cycles[cycle_lane]>cycles)cycles<=lane_cycles[cycle_lane];
                cycle_lane<=cycle_lane+1'b1;
                if(&cycle_lane)state<=REPORT;
            end
            REPORT:begin
                if(pending!=0)begin outcome<=1;answer<=lane_answer[first];pending[first]<=0;end
                else if(live!=0 || (p==4 && !wave))outcome<=2;
                else begin outcome<=0;resumable<=0;end
                done<=1;busy<=0;state<=IDLE;
            end
        endcase
    end
endmodule
