// Independent variable-latency lanes. AXI4-Lite uses the same bus protocol as the general overlay.
module long_search #(parameter integer LANES=24
) (
    (* X_INTERFACE_INFO = "xilinx.com:signal:clock:1.0 s_axi_aclk CLK",
       X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF S_AXI, ASSOCIATED_RESET s_axi_aresetn" *)
    input wire s_axi_aclk,
    (* X_INTERFACE_INFO = "xilinx.com:signal:reset:1.0 s_axi_aresetn RST",
       X_INTERFACE_PARAMETER = "POLARITY ACTIVE_LOW" *)
    input wire s_axi_aresetn,
    (* X_INTERFACE_PARAMETER = "XIL_INTERFACENAME S_AXI, PROTOCOL AXI4LITE, DATA_WIDTH 32, ADDR_WIDTH 12, READ_WRITE_MODE READ_WRITE" *)
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI AWADDR" *)
    input wire [11:0] s_axi_awaddr,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI AWPROT" *)
    input wire [2:0] s_axi_awprot,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI AWVALID" *)
    input wire s_axi_awvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI AWREADY" *)
    output wire s_axi_awready,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI WDATA" *)
    input wire [31:0] s_axi_wdata,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI WSTRB" *)
    input wire [3:0] s_axi_wstrb,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI WVALID" *)
    input wire s_axi_wvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI WREADY" *)
    output wire s_axi_wready,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI BRESP" *)
    output wire [1:0] s_axi_bresp,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI BVALID" *)
    output wire s_axi_bvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI BREADY" *)
    input wire s_axi_bready,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI ARADDR" *)
    input wire [11:0] s_axi_araddr,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI ARPROT" *)
    input wire [2:0] s_axi_arprot,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI ARVALID" *)
    input wire s_axi_arvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI ARREADY" *)
    output wire s_axi_arready,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI RDATA" *)
    output wire [31:0] s_axi_rdata,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI RRESP" *)
    output wire [1:0] s_axi_rresp,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI RVALID" *)
    output wire s_axi_rvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 S_AXI RREADY" *)
    input wire s_axi_rready
);
    wire clk=s_axi_aclk;
    reg aw_held, w_held, bvalid, rvalid;
    reg [9:0] write_word;
    reg [31:0] write_data, read_data;
    reg [3:0] byte_en;
    wire write_fire = aw_held && w_held && !bvalid;
    assign s_axi_awready = !aw_held && !bvalid;
    assign s_axi_wready = !w_held && !bvalid;
    assign s_axi_bresp = 0;
    assign s_axi_bvalid = bvalid;
    assign s_axi_arready = !rvalid;
    assign s_axi_rdata=read_data;
    assign s_axi_rvalid=rvalid;
    assign s_axi_rresp=0;
    reg busy, finished, capture;
    reg [25:0] limit;
    reg [15:0] horizon;
    reg [4:0] selected;
    reg [31:0] cycles;
    wire command=write_fire && write_word==1 && byte_en[0];
    wire start=command && write_data[0] && !busy;
    wire abort_run=command && write_data[2];
    wire [LANES-1:0] done, paused;
    wire [25:0] seed[0:LANES-1];
    wire [31:0] hits[0:LANES-1];
    wire [63:0] sum[0:LANES-1];
    genvar n;
    generate for(n=0;n<LANES;n=n+1) begin: workers
        long_lane #(.LANE(n),.LANES(LANES)) lane(.clk(clk),.reset(!s_axi_aresetn),
           .start(start),.abort_run(abort_run),.capture(capture),
           .ack(command && write_data[1] && selected==n),.limit(limit),.horizon(horizon),
           .done(done[n]),.paused(paused[n]),.seed(seed[n]),.hits(hits[n]),.sum(sum[n]));
    end endgenerate
    always @(posedge clk) begin
        if(!s_axi_aresetn) begin
            aw_held<=0; w_held<=0; bvalid<=0; rvalid<=0; busy<=0; finished<=0;
            cycles<=0; capture<=0; selected<=0; limit<=1; horizon<=256;
        end else begin
            if(s_axi_awready && s_axi_awvalid) begin aw_held<=1; write_word<=s_axi_awaddr[11:2]; end
            if(s_axi_wready && s_axi_wvalid) begin w_held<=1; byte_en<=s_axi_wstrb; write_data<=s_axi_wdata; end
            if(s_axi_bready && bvalid) bvalid<=0;
            if(write_fire) begin
                aw_held<=0; w_held<=0; bvalid<=1;
                if(write_word==5 && byte_en[0]) selected<=write_data[4:0];
                if(!busy) begin
                    if(write_word==2 && (&byte_en)) limit<=write_data[25:0];
                    if(write_word==3 && (&byte_en)) horizon<=write_data[15:0];
                    if(write_word==4 && byte_en[0]) capture<=write_data[0];
                end
            end
            if(start) begin busy<=1; finished<=0; cycles<=0; end
            else if(abort_run || (busy && (&done))) begin busy<=0; finished<=1; end
            else if(busy) cycles<=cycles+1'b1;
            if(s_axi_rready && rvalid) rvalid<=0;
            if(s_axi_arvalid && s_axi_arready) begin
                rvalid<=1;
                case(s_axi_araddr[11:2])
                    0:read_data<=32'h4c4e4731;
                    1:read_data<={30'b0,finished,busy};
                    2:read_data<=limit;
                    3:read_data<=horizon;
                    6:read_data<=paused;
                    7:read_data<=cycles;
                    8:read_data<=hits[selected];
                    9:read_data<=sum[selected][31:0];
                    10:read_data<=sum[selected][63:32];
                    11:read_data<=seed[selected];
                    12:read_data<=LANES;
                    default:read_data<=0;
                endcase
            end
        end
    end
endmodule
