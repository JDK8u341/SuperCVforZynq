// A page holds 128 (on,off) input pairs followed by 128 (count,minimum)
// pairs. Read and write complete 16-beat bursts; the final burst is padded.
module orbit_cube_dma(input clk,resetn,start,input [31:0] base,length,
    input core_done,core_fault,input [63:0] total,minimum,
    output core_start,output reg [63:0] pins_on,pins_off,output reg busy,done,fault,
    output [31:0] araddr,output arvalid,input arready,input [63:0] rdata,
    input rvalid,rlast,input [1:0] rresp,output rready,
    output [31:0] awaddr,output awvalid,input awready,output [63:0] wdata,
    output wvalid,wlast,input wready,input bvalid,input [1:0] bresp,output bready);
    localparam IDLE=0,AR=1,READ=2,SELECT=3,ISSUE=4,WAIT_CORE=5,WRITE=6,RESP=7;
    reg [2:0] state;
    reg [3:0] group_id,beat;
    reg [2:0] slot;
    reg [7:0] remaining;
    reg aw_pending,invalid;
    reg [63:0] live[0:7],dead[0:7],counts[0:7],mins[0:7];
    assign araddr=base+{group_id,7'd0},awaddr=base+32'd2048+{group_id,7'd0};
    assign arvalid=state==AR,rready=state==READ;
    assign awvalid=aw_pending,wvalid=state==WRITE,wlast=&beat,bready=state==RESP;
    // Suppress stale results in padding so every byte written is defined.
    assign wdata={1'b0,beat[3:1]}>=remaining ? 0 : beat[0] ? mins[beat[3:1]] : counts[beat[3:1]];
    assign core_start=state==ISSUE;
    always @(posedge clk)begin
        if(!resetn)begin state<=IDLE;busy<=0;done<=0;fault<=0;aw_pending<=0;end
        else begin
            if(awvalid && awready)aw_pending<=0;
            case(state)
                IDLE:if(start)begin
                    fault<=0;done<=0;busy<=1;group_id<=0;remaining<=length[7:0];
                    beat<=0;invalid<=0;
                    if(base[11:0]!=0 || length==0 || length>128)begin fault<=1;done<=1;busy<=0;end
                    else state<=AR;
                end
                AR:if(arready)state<=READ;
                READ:if(rvalid)begin
                    if(beat[0])dead[beat[3:1]]<=rdata;else live[beat[3:1]]<=rdata;
                    if(rresp!=0 || (rlast!=(&beat)))invalid<=1;
                    if(rlast)begin
                        if(!(&beat) || invalid || rresp!=0)begin fault<=1;done<=1;busy<=0;state<=IDLE;end
                        else begin slot<=0;state<=SELECT;end
                    end
                    beat<=beat+1'b1;
                end
                SELECT:begin pins_on<=live[slot];pins_off<=dead[slot];state<=ISSUE;end
                ISSUE:state<=WAIT_CORE;
                WAIT_CORE:if(core_done)begin
                    if(core_fault)begin fault<=1;done<=1;busy<=0;state<=IDLE;end
                    else begin
                        counts[slot]<=total;mins[slot]<=minimum;
                        if((&slot) || {1'b0,slot}+1'b1==remaining)begin
                            beat<=0;aw_pending<=1;state<=WRITE;
                        end else begin slot<=slot+1'b1;state<=SELECT;end
                    end
                end
                WRITE:if(wready)begin if(&beat)state<=RESP;beat<=beat+1'b1;end
                RESP:if(bvalid)begin
                    if(bresp!=0 || remaining<=8)begin fault<=bresp!=0;done<=1;busy<=0;state<=IDLE;end
                    else begin remaining<=remaining-8;group_id<=group_id+1'b1;state<=AR;end
                end
            endcase
        end
    end
endmodule
