// One resident two-row marginal. Four banks enumerate the low bit of each row
// together. A batch brings masks from HP0 and returns 128 counts via AXI-Lite.
module marginal_core(input clk,resetn,start,input [31:0] base,input [16:0] words,
    input [7:0] count,input load_table,direct,input [63:0] single_mask,input [7:0] row_mask,input [7:0] result_addr,
    output [31:0] result_data,output reg busy,done,fault,output reg [31:0] cycles,
    output reg [31:0] araddr,output arvalid,input arready,input [63:0] rdata,
    input rvalid,rlast,input [1:0] rresp,output rready);
    localparam IDLE=0,ADDR=1,READ=2,FETCH=3,DECODE=4,ENUM=5,DRAIN=6;
    reg [2:0] state;
    reg [16:0] received;
    reg [7:0] query;
    reg resident;
    reg [7:0] loaded_mask;
    reg [63:0] masks[0:127];
    reg [63:0] selected;
    reg [63:0] results[0:127];
    assign result_data=result_addr[0] ? results[result_addr[7:1]][63:32] : results[result_addr[7:1]][31:0];
    assign arvalid=state==ADDR;
    assign rready=state==READ;
    wire beat=rready && rvalid;
    wire [19:0] on_bits=selected[19:0],off_bits=selected[51:32];
    wire [15:0] on_compact={on_bits[17:10],on_bits[7:0]};
    wire [15:0] off_compact={off_bits[17:10],off_bits[7:0]};
    wire [15:0] all_bits={row_mask,row_mask};
    wire [15:0] available=all_bits & ~(on_compact|off_compact);
    reg [13:0] fixed_on,free_bits,subset;
    wire [13:0] lookup=fixed_on|subset;
    wire [13:0] next_subset=(subset-free_bits)&free_bits;
    reg [3:0] enable_lane;
    wire [63:0] bank_value[0:3];
    genvar lane;
    generate for(lane=0;lane<4;lane=lane+1) begin: banks
        (* ram_style="block" *) reg [63:0] mem[0:16383];
        reg [63:0] q;
        always @(posedge clk) begin
            if(beat && load_table && received[1:0]==lane) mem[received[15:2]]<=rdata;
            q<=mem[lookup];
        end
        assign bank_value[lane]=enable_lane[lane] ? q : 64'd0;
        always @(posedge clk) if(state==DECODE)
            enable_lane[lane]<=(({on_compact[8],on_compact[0]} & lane)=={on_compact[8],on_compact[0]}) &&
                                (({off_compact[8],off_compact[0]} & lane)==0);
    end endgenerate
    reg [63:0] a,b,combined,total;
    reg [2:0] valid,last;
    always @(posedge clk) begin
        a<=bank_value[0]+bank_value[1];
        b<=bank_value[2]+bank_value[3];
        combined<=a+b;
        valid<={valid[1:0],state==ENUM};
        last<={last[1:0],next_subset==0};
        if(!resetn) begin
            state<=IDLE;busy<=0;done<=0;fault<=0;valid<=0;resident<=0;cycles<=0;
        end else begin
            if(busy) cycles<=cycles+1'b1;
            if(valid[2]) total<=total+combined;
            case(state)
                IDLE: if(start) begin
                    busy<=1;done<=0;fault<=0;cycles<=0;received<=0;query<=0;araddr<=base;
                    if(load_table) resident<=0;
                    if(direct && !load_table && count==1 && resident && row_mask==loaded_mask) begin
                        selected<=single_mask;state<=DECODE;
                    end else if(direct || base[6:0]!=0 || words==0 || words[3:0]!=0 ||
                       (load_table ? words!=65536 : (!resident || row_mask!=loaded_mask ||
                        count==0 || count>128 || words!=((({9'd0,count}+15)>>4)<<4)))) begin
                        busy<=0;done<=1;fault<=1;
                    end else state<=ADDR;
                end
                ADDR: if(arready) state<=READ;
                READ: if(beat) begin
                    if(!load_table) masks[received[6:0]]<=rdata;
                    received<=received+1'b1;
                    if(rresp!=0 || rlast!=(received[3:0]==15)) fault<=1;
                    if(rlast) begin
                        if(received+1'b1>=words || fault || rresp!=0 || received[3:0]!=15) begin
                            if(load_table || fault || rresp!=0 || received[3:0]!=15) begin
                                if(load_table) begin
                                    resident<=!fault && rresp==0 && received[3:0]==15;
                                    loaded_mask<=row_mask;
                                end
                                busy<=0;done<=1;state<=IDLE;
                            end else state<=FETCH;
                        end else begin araddr<=araddr+128;state<=ADDR;end
                    end
                end
                FETCH: begin selected<=masks[query[6:0]];state<=DECODE;end
                DECODE: begin
                    if((selected[31:0]&selected[63:32])!=0 ||
                       ((selected[31:0]|selected[63:32]) & ~{14'd0,row_mask,2'b0,row_mask})!=0) begin
                        fault<=1;busy<=0;done<=1;state<=IDLE;
                    end else begin
                        fixed_on<={on_compact[15:9],on_compact[7:1]};
                        free_bits<={available[15:9],available[7:1]};
                        subset<=0;total<=0;state<=ENUM;
                    end
                end
                ENUM: begin subset<=next_subset; if(next_subset==0) state<=DRAIN; end
                DRAIN: if(valid[2] && last[2]) begin
                    results[query[6:0]]<=total+combined;
                    if(query+1'b1==count) begin busy<=0;done<=1;state<=IDLE;end
                    else begin query<=query+1'b1;state<=FETCH;end
                end
            endcase
        end
    end
endmodule
