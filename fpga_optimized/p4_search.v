// AXI4-Lite register bridge shared structurally with the production search IP.
module p4_search (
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
    assign s_axi_rdata = read_data;
    assign s_axi_rvalid = rvalid;
    assign s_axi_rresp = 0;
    function [31:0] merge_bytes;
        input [31:0] old_word, new_word;
        input [3:0] enable;
        integer k;
        begin
            for (k=0; k<4; k=k+1)
                merge_bytes[8*k+:8] = enable[k] ? new_word[8*k+:8] : old_word[8*k+:8];
        end
    endfunction

    reg [31:0] cfg, selector;
    wire busy, done;
    wire [31:0] count, cycles, lane_count, found_id, reps;
    wire [63:0] id_sum;
    wire command=write_fire && write_word==1 && byte_en[0] && write_data[0] && !busy;
    p4_core core(clk,s_axi_aresetn,command,cfg[0],cfg[3:1],cfg[5:4],selector[12:8],
                 selector[5:0],busy,done,count,id_sum,cycles,lane_count,found_id,reps);
    always @(posedge clk) begin
        if (!s_axi_aresetn) begin
            aw_held<=0; w_held<=0; bvalid<=0; rvalid<=0; read_data<=0; cfg<=0; selector<=0;
        end else begin
            if (s_axi_awready && s_axi_awvalid) begin aw_held<=1; write_word<=s_axi_awaddr[11:2]; end
            if (s_axi_wready && s_axi_wvalid) begin w_held<=1; write_data<=s_axi_wdata; byte_en<=s_axi_wstrb; end
            if (s_axi_bready) bvalid<=0;
            if (write_fire) begin
                aw_held<=0; w_held<=0; bvalid<=1;
                if (write_word==2 && !busy) cfg<=merge_bytes(cfg,write_data,byte_en);
                if (write_word==8) selector<=merge_bytes(selector,write_data,byte_en);
            end
            if (s_axi_rready) rvalid<=0;
            if (s_axi_arready && s_axi_arvalid) begin
                rvalid<=1;
                case (s_axi_araddr[11:2])
                    0: read_data<=32'h50345331;
                    1: read_data<={30'd0,done,busy};
                    2: read_data<=cfg;
                    3: read_data<=count;
                    4: read_data<=id_sum[31:0];
                    5: read_data<=id_sum[63:32];
                    6: read_data<=cycles;
                    7: read_data<=reps;
                    8: read_data<=selector;
                    9: read_data<=found_id;
                    10: read_data<=lane_count;
                    11: read_data<=`P4_LANES;
                    default: read_data<=0;
                endcase
            end
        end
    end
endmodule

