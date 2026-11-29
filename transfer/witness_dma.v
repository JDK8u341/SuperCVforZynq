// A single outstanding 16-beat read or write. The host owns a page-aligned
// 768-byte buffer: 128 u32 queries followed by 128 u16 results. Short batches
// round up to whole bursts; all accesses remain inside the allocated buffer.
module witness_dma(input clk,resetn,start,enable,input [31:0] base,count,
    input core_done,core_fault,output core_start,output reg busy,done,fault,
    output query_we,output [6:0] query_addr,output [31:0] query_data,
    output [5:0] result_addr,input [31:0] result_data,
    output [31:0] araddr,output arvalid,input arready,input [63:0] rdata,
    input rvalid,rlast,input [1:0] rresp,output rready,
    output [31:0] awaddr,output awvalid,input awready,output [63:0] wdata,
    output wvalid,wlast,input wready,input bvalid,input [1:0] bresp,output bready);
    localparam IDLE=0, AR=1, LO=2, HI=3, START_CORE=4, WAIT_CORE=5,
               PREP=6, UPPER=7, SEND=8, RESP=9;
    reg [3:0] state;
    reg [5:0] beat;
    reg [31:0] saved,low_word;
    reg addr_pending,failed;
    reg [1:0] last_read;
    reg last_write;
    assign araddr=base+{beat[5:4],7'b0};
    assign arvalid=state==AR;
    assign rready=state==LO;
    assign query_we=(state==LO && rvalid) || state==HI;
    assign query_data=(state==HI) ? saved : rdata[31:0];
    assign query_addr={beat,state==HI};
    assign core_start=state==START_CORE;
    assign result_addr={beat[4:0],state!=PREP};
    assign awaddr=base+512+{beat[4],7'b0};
    assign awvalid=addr_pending;
    assign wdata={result_data,low_word};
    assign wvalid=state==SEND;
    assign wlast=&beat[3:0];
    assign bready=state==RESP;
    wire [6:0] final_query=count[6:0]-1'b1;
    always @(posedge clk)begin
        if(!resetn)begin state<=IDLE;busy<=0;done<=0;fault<=0;addr_pending<=0;end
        else begin
            if(awvalid && awready)addr_pending<=0;
            case(state)
                IDLE:if(start && enable)begin
                    done<=0;fault<=0;busy<=1;beat<=0;failed<=0;
                    last_read<=final_query[6:5];last_write<=final_query[6];
                    if(count==0 || count>128 || base[11:0]!=0)begin
                        done<=1;fault<=1;busy<=0;
                    end else state<=AR;
                end
                AR:if(arready)state<=LO;
                LO:if(rvalid)begin
                    saved<=rdata[63:32];
                    if(rresp!=0 || rlast!=(&beat[3:0]))failed<=1;
                    // An early RLAST means the slave has retired this burst.
                    if(rlast && !(&beat[3:0]))begin busy<=0;done<=1;fault<=1;state<=IDLE;end
                    else state<=HI;
                end
                HI:begin
                    beat<=beat+1'b1;
                    if(!(&beat[3:0]))state<=LO;
                    else if(failed)begin busy<=0;done<=1;fault<=1;state<=IDLE;end
                    else if(beat[5:4]==last_read)state<=START_CORE;
                    else state<=AR;
                end
                START_CORE:state<=WAIT_CORE;
                WAIT_CORE:if(core_done)begin
                    if(core_fault)begin busy<=0;done<=1;fault<=1;state<=IDLE;end
                    else begin beat<=0;addr_pending<=1;state<=PREP;end
                end
                PREP:begin low_word<=result_data;state<=UPPER;end
                UPPER:state<=SEND;
                SEND:if(wready)begin
                    if(wlast)state<=RESP;
                    else begin beat<=beat+1'b1;state<=PREP;end
                end
                RESP:if(bvalid)begin
                    if(bresp!=0 || beat[4]==last_write)begin
                        fault<=bresp!=0;done<=1;busy<=0;state<=IDLE;
                    end else begin beat<=beat+1'b1;addr_pending<=1;state<=PREP;end
                end
            endcase
        end
    end
endmodule
