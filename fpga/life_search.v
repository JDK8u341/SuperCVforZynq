// Parallel autonomous finite support B3/S23 search tiles. See fpga/README.md.
module life_search #(parameter integer LANES=4, parameter integer FAST_SCAN=0,
                     parameter integer PRIMITIVE=0) (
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

    reg [31:0] cfg [0:6]; // word addresses 2 through 8
    reg [255:0] fixed_tile, must_live, must_dead;
    reg [3:0] state;
    localparam IDLE=0, LOAD=1, WARM=2, CAPTURE=3, SUM_ROWS=4, QUALIFY=5,
               RUN_PERIOD=6, COMPARE=7, REPORT=8, WAIT_ACK=9, ADVANCE=10;
    wire busy = state!=IDLE;
    reg done;
    wire command = write_fire && write_word==1 && byte_en[0];
    wire start = command && write_data[0];
    wire ack = command && write_data[1];
    wire abort_run = command && write_data[2];
    reg [24:0] group_base, result_base;
    reg [24:0] next_load_base;
    reg result_queued, last_result;
    reg [5:0] result_size;
    reg [31:0] remaining, processed, hits;
    reg [63:0] cycles;
    reg [15:0] steps_left;
    reg [LANES-1:0] result_mask;
    wire [15:0] period = cfg[4][31:16];
    wire [15:0] transient_steps = cfg[4][15:0];
    wire evolve = state==WARM || state==RUN_PERIOD || (state==CAPTURE && period!=0)
                || (state==SUM_ROWS && period>1) || (state==QUALIFY && period>2);
    // These states see T+1, T+2, and T+3..T+P-1 respectively.
    wire observe_early = PRIMITIVE && cfg[6][5] && cfg[6][3:0]==0
                      && ((state==SUM_ROWS && period>1) || (state==QUALIFY && period>2)
                          || state==RUN_PERIOD);
    wire [LANES-1:0] matched;
    wire [5:0] valid_lanes = remaining>=LANES ? LANES : remaining[5:0];
    wire [24:0] group_stride = cfg[2][24:0]*LANES;
    wire load_tile = state==LOAD || (FAST_SCAN && state==COMPARE && remaining>LANES);
    wire [24:0] load_base = FAST_SCAN ? next_load_base : group_base;
    // Six output bits cover the largest legal group (32 candidates).
    // Synthesis maps this to a constant-width popcount for the chosen LANES.
    function [5:0] mask_count;
        input [LANES-1:0] bits;
        integer i;
        begin
            mask_count=0;
            for (i=0; i<LANES; i=i+1) mask_count=mask_count+bits[i];
        end
    endfunction
    wire [5:0] hit_count = mask_count(result_mask);
    localparam [7:0] LANE_BYTE = LANES;
    genvar lane;
    generate for (lane=0; lane<LANES; lane=lane+1) begin: tiles
        wire [24:0] lane_seed = load_base + cfg[2][24:0]*lane;
        wire lane_match;
        life_lane tile(
            .clk(clk), .load_tile(load_tile), .evolve(evolve),
            .capture(state==CAPTURE), .sum_rows(state==SUM_ROWS), .qualify(state==QUALIFY),
            .seed(lane_seed & cfg[3][24:0]), .fixed_tile(fixed_tile),
            .must_live(must_live), .must_dead(must_dead),
            .dx(cfg[6][1:0]), .dy(cfg[6][3:2]),
            .pop_min(cfg[5][8:0]), .pop_max(cfg[5][24:16]),
            .check_reference(period!=0), .observe_early(observe_early), .matched(lane_match));
        assign matched[lane] = remaining>lane && lane_match;
    end endgenerate

    wire [9:0] read_word = s_axi_araddr[11:2];
    integer j;
    always @(posedge clk) begin
        if (!s_axi_aresetn) begin
            aw_held<=0; w_held<=0; bvalid<=0; rvalid<=0; read_data<=0;
            cfg[0]<=0; cfg[1]<=1; cfg[2]<=1; cfg[3]<=32'h01ffffff;
            cfg[4]<=32'h00010000; cfg[5]<=32'h01000001; cfg[6]<=0;
            fixed_tile<=0; must_live<=0; must_dead<=0;
        end else begin
            if (s_axi_awready && s_axi_awvalid) begin
                aw_held<=1;
                write_word<=s_axi_awaddr[11:2];
            end
            if (s_axi_wready && s_axi_wvalid) begin
                w_held<=1; write_data<=s_axi_wdata; byte_en<=s_axi_wstrb;
            end
            if (s_axi_bready) bvalid<=0;
            if (write_fire) begin
                aw_held<=0; w_held<=0; bvalid<=1;
                if (!busy) begin
                    for (j=0; j<7; j=j+1)
                        if (write_word==2+j) cfg[j]<=merge_bytes(cfg[j],write_data,byte_en);
                    for (j=0; j<8; j=j+1) begin
                        if (write_word==16+j) fixed_tile[32*j+:32]<=merge_bytes(fixed_tile[32*j+:32],write_data,byte_en);
                        if (write_word==24+j) must_live[32*j+:32]<=merge_bytes(must_live[32*j+:32],write_data,byte_en);
                        if (write_word==32+j) must_dead[32*j+:32]<=merge_bytes(must_dead[32*j+:32],write_data,byte_en);
                    end
                end
            end
            if (s_axi_rready) rvalid<=0;
            if (s_axi_arready && s_axi_arvalid) begin
                rvalid<=1;
                case (read_word)
                    0: read_data<=32'h4c494631;
                    1: read_data<={29'b0,done,(state==WAIT_ACK),busy};
                    9: read_data<={7'b0,result_base};
                    10: read_data<=result_mask;
                    11: read_data<=processed;
                    12: read_data<=hits;
                    13: read_data<=cycles[31:0];
                    14: read_data<=cycles[63:32];
                    15: read_data<={24'h001005,LANE_BYTE};
                    40: read_data<={30'b0,(PRIMITIVE!=0),(FAST_SCAN!=0)};
                    default: begin
                        read_data<=0;
                        for (j=0; j<7; j=j+1) if (read_word==2+j) read_data<=cfg[j];
                        for (j=0; j<8; j=j+1) begin
                            if (read_word==16+j) read_data<=fixed_tile[32*j+:32];
                            if (read_word==24+j) read_data<=must_live[32*j+:32];
                            if (read_word==32+j) read_data<=must_dead[32*j+:32];
                        end
                    end
                endcase
            end
        end
    end

    always @(posedge clk) begin
        if (!s_axi_aresetn) begin
            state<=IDLE; done<=0; remaining<=0; steps_left<=0;
            group_base<=0; result_base<=0; result_mask<=0;
            next_load_base<=0; result_queued<=0; last_result<=0; result_size<=0;
            hits<=0; processed<=0; cycles<=0;
        end else if (abort_run) begin
            state<=IDLE; done<=1; result_queued<=0;
        end else begin
            if (busy && state!=WAIT_ACK) cycles<=cycles+1'b1;
            // At COMPARE the following candidate enters the tile while the
            // previous comparison is registered. The counters consume that
            // register on the next clock alongside the next group's work.
            result_queued<=FAST_SCAN && state==COMPARE;
            if (FAST_SCAN && result_queued) begin
                hits<=hits+hit_count; processed<=processed+result_size;
            end
            if (FAST_SCAN && load_tile) next_load_base<=next_load_base+group_stride;
            case (state)
                IDLE: if (start) begin
                    group_base<=cfg[0][24:0]; remaining<=cfg[1];
                    next_load_base<=cfg[0][24:0];
                    processed<=0; hits<=0; cycles<=0; result_mask<=0;
                    done<=cfg[1]==0;
                    if (cfg[1]!=0) state<=LOAD;
                end
                LOAD: begin
                    steps_left<=transient_steps;
                    state<=transient_steps==0 ? CAPTURE : WARM;
                end
                WARM: begin
                    steps_left<=steps_left-1'b1;
                    if (steps_left==1) state<=CAPTURE;
                end
                CAPTURE: state<=SUM_ROWS;
                SUM_ROWS: state<=QUALIFY;
                QUALIFY: begin
                    steps_left<=period-16'd3;
                    state<=period>3 ? RUN_PERIOD : COMPARE;
                end
                RUN_PERIOD: begin
                    steps_left<=steps_left-1'b1;
                    if (steps_left==1) state<=COMPARE;
                end
                COMPARE: begin
                    result_mask<=matched; result_base<=group_base; state<=REPORT;
                    if (FAST_SCAN) begin
                        result_size<=valid_lanes; last_result<=remaining<=LANES;
                        if (remaining>LANES) begin
                            group_base<=next_load_base; remaining<=remaining-LANES;
                            if (cfg[6][4]) begin
                                steps_left<=transient_steps;
                                state<=transient_steps==0 ? CAPTURE : WARM;
                            end
                        end
                    end
                end
                REPORT: begin
                    if (FAST_SCAN) begin
                        if (!cfg[6][4] && result_mask!=0) state<=WAIT_ACK;
                        else if (last_result) begin state<=IDLE; done<=1; end
                        else begin
                            steps_left<=transient_steps;
                            state<=transient_steps==0 ? CAPTURE : WARM;
                        end
                    end else begin
                        processed<=processed+valid_lanes;
                        hits<=hits+hit_count;
                        state<=!cfg[6][4] && result_mask!=0 ? WAIT_ACK : ADVANCE;
                    end
                end
                WAIT_ACK: if (ack) begin
                    if (!FAST_SCAN) state<=ADVANCE;
                    else if (last_result) begin state<=IDLE; done<=1; end
                    else begin
                        steps_left<=transient_steps;
                        state<=transient_steps==0 ? CAPTURE : WARM;
                    end
                end
                ADVANCE: begin
                    if (remaining<=LANES) begin
                        state<=IDLE; done<=1;
                    end else begin
                        group_base<=group_base+cfg[2][24:0]*LANES;
                        remaining<=remaining-LANES;
                        state<=LOAD;
                    end
                end
                default: state<=IDLE;
            endcase
        end
    end
endmodule
