// AXI4-Lite register bridge shared structurally with the production search IP.
module transfer_search #(parameter SIGNATURE=0, parameter LAYERED=0, parameter SEAM=0, parameter FAST=0, parameter INPUT_REG=0, parameter MARGINAL=0, parameter FRONTIER=0, parameter FARM=0, parameter SMALL_ORBIT=0, parameter WITNESS_INDEX=0, parameter INDEX_FILTER=0, parameter INDEX_DMA=0, parameter ORBIT_PIPE=0, parameter ORBIT_SPLIT=0, parameter ORBIT_CUBES=0) (
    (* X_INTERFACE_INFO = "xilinx.com:signal:clock:1.0 s_axi_aclk CLK",
       X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF S_AXI:M_AXI, ASSOCIATED_RESET s_axi_aresetn" *)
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
    input wire s_axi_rready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI AWADDR" *) output wire [31:0] m_axi_awaddr,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI AWLEN" *) output wire [7:0] m_axi_awlen,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI AWSIZE" *) output wire [2:0] m_axi_awsize,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI AWBURST" *) output wire [1:0] m_axi_awburst,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI AWCACHE" *) output wire [3:0] m_axi_awcache,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI AWPROT" *) output wire [2:0] m_axi_awprot,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI AWVALID" *) output wire m_axi_awvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI AWREADY" *) input wire m_axi_awready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI WDATA" *) output wire [63:0] m_axi_wdata,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI WSTRB" *) output wire [7:0] m_axi_wstrb,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI WVALID" *) output wire m_axi_wvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI WLAST" *) output wire m_axi_wlast,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI WREADY" *) input wire m_axi_wready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI BRESP" *) input wire [1:0] m_axi_bresp,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI BVALID" *) input wire m_axi_bvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI BREADY" *) output wire m_axi_bready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI ARADDR", X_INTERFACE_PARAMETER="XIL_INTERFACENAME M_AXI, PROTOCOL AXI4, DATA_WIDTH 64, ADDR_WIDTH 32, READ_WRITE_MODE READ_WRITE, MAX_BURST_LENGTH 16, NUM_READ_OUTSTANDING 4, NUM_WRITE_OUTSTANDING 1" *) output wire [31:0] m_axi_araddr,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI ARLEN" *) output wire [7:0] m_axi_arlen,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI ARSIZE" *) output wire [2:0] m_axi_arsize,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI ARBURST" *) output wire [1:0] m_axi_arburst,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI ARCACHE" *) output wire [3:0] m_axi_arcache,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI ARPROT" *) output wire [2:0] m_axi_arprot,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI ARVALID" *) output wire m_axi_arvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI ARREADY" *) input wire m_axi_arready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI RDATA" *) input wire [63:0] m_axi_rdata,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI RLAST" *) input wire m_axi_rlast,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI RRESP" *) input wire [1:0] m_axi_rresp,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI RVALID" *) input wire m_axi_rvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 M_AXI RREADY" *) output wire m_axi_rready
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

    assign m_axi_arlen=15, m_axi_arsize=3, m_axi_arburst=1, m_axi_arcache=3, m_axi_arprot=0;
    assign m_axi_awlen=15,m_axi_awsize=3,m_axi_awburst=1,m_axi_awcache=3,m_axi_awprot=0,m_axi_wstrb=8'hff;
    generate if((!INDEX_DMA || !WITNESS_INDEX) && ORBIT_CUBES<2) begin
        assign m_axi_awaddr=0,m_axi_awvalid=0,m_axi_wdata=0,m_axi_wvalid=0,m_axi_wlast=0,m_axi_bready=0;
    end endgenerate
    reg [31:0] base,edges,joins,height;
    wire busy,done,fault;
    wire [63:0] answer;
    wire [31:0] cycles;
    wire start=write_fire && write_word==1 && byte_en[0] && write_data[0] && !busy;
    reg [31:0] rule0,rule1,rule2,rule3;
    reg [63:0] single_mask;
    always @(posedge clk) if(MARGINAL && write_fire && !busy && byte_en==15) begin
        if(write_word==9) single_mask[31:0]<=write_data;
        if(write_word==10) single_mask[63:32]<=write_data;
    end
    wire [31:0] marginal_result;
    wire [1:0] search_outcome;
    wire [63:0] orbit_count;
    wire [10:0] list_a,list_b;
    generate if(ORBIT_CUBES)begin: cube_census
        wire dma=ORBIT_CUBES>=2 && height[31];
        wire build=ORBIT_CUBES==3 && height[30];
        wire projected=height[29];
        wire build_busy,build_done,build_fault,save_hit;
        wire [63:0] save_seed,build_count;
        wire [31:0] build_cycles;
        wire [1:0] build_outcome;
        wire [10:0] build_a,build_b;
        reg [14:0] saved;
        wire [31:0] query_cycles;
        wire [63:0] query_count;
        if(ORBIT_CUBES==3)begin: builder
            reg [63:0] partition;
            wire rule_we=write_fire && !busy && write_word[9:4]==1 && byte_en==15;
            // AXI cannot accept another write until the previous B response.
            // Stage rule writes locally before broadcasting to both compilers.
            reg rule_valid;
            reg [3:0] rule_address;
            (* max_fanout=24 *) reg [31:0] rule_payload;
            always @(posedge clk)begin
                rule_valid<=s_axi_aresetn && rule_we;
                rule_address<=write_word[3:0];
                rule_payload<=write_data;
            end
            always @(posedge clk)if(write_fire && !busy && byte_en==15)begin
                if(write_word==48)partition[31:0]<=write_data;
                if(write_word==49)partition[63:32]<=write_data;
            end
            wire db,dd,df,dh,sb,sd,sf,sh;
            wire [63:0] ds,ss,dc,dm,sm;
            wire [31:0] sc,dt,st;
            wire [1:0] outcome;
            orbit_pipe direct(clk,s_axi_aresetn,start && build && !projected,base,edges,
                {rule1,rule0},{rule3,rule2},rule_valid,rule_address,rule_payload,
                db,dd,df,dm,dc,dt,outcome,dh,ds);
            orbit_split split(clk,s_axi_aresetn,start && build && projected,base,
                {rule1,rule0},{rule3,rule2},partition,rule_valid,rule_address,rule_payload,
                1'b0,1'b0,10'b0,sb,sd,sf,sm,sc,st,build_a,build_b,sh,ss);
            assign build_busy=projected ? sb : db,build_done=projected ? sd : dd,
                build_fault=projected ? sf : df,build_cycles=projected ? st : dt,
                build_outcome=projected ? 0 : outcome,build_count=projected ? {32'd0,sc} : dc,
                save_hit=projected ? sh : dh,save_seed=projected ? ss : ds;
            always @(posedge clk)begin
                if(!s_axi_aresetn || (start && build))saved<=0;
                else if(save_hit && !saved[14])saved<=saved+1'b1;
            end
        end else begin
            assign build_busy=0,build_done=0,build_fault=0,build_cycles=0,build_count=0,
                build_outcome=0,build_a=0,build_b=0,save_hit=0,save_seed=0;
        end
        assign list_a=build_a,list_b=build_b;
        wire core_busy,core_done,core_fault,dma_start,dma_busy,dma_done,dma_fault;
        wire [63:0] dma_on,dma_off;
        if(ORBIT_CUBES>=2)begin
            orbit_cube_dma mover(clk,s_axi_aresetn,start && dma,joins,{1'b0,height[30:0]},
                core_done,core_fault,query_count,answer,dma_start,dma_on,dma_off,dma_busy,dma_done,dma_fault,
                m_axi_araddr,m_axi_arvalid,m_axi_arready,m_axi_rdata,m_axi_rvalid,m_axi_rlast,m_axi_rresp,m_axi_rready,
                m_axi_awaddr,m_axi_awvalid,m_axi_awready,m_axi_wdata,m_axi_wvalid,m_axi_wlast,m_axi_wready,
                m_axi_bvalid,m_axi_bresp,m_axi_bready);
        end else begin
            assign m_axi_arvalid=0,m_axi_araddr=0,m_axi_rready=0;
            assign dma_start=0,dma_busy=0,dma_done=0,dma_fault=0,dma_on=0,dma_off=0;
        end
        assign search_outcome=build ? build_outcome : 0,busy=build ? build_busy : dma ? dma_busy : core_busy,
            done=build ? build_done : dma ? dma_done : core_done,fault=build ? build_fault : dma ? dma_fault : core_fault;
        assign orbit_count=build ? build_count : query_count,cycles=build ? build_cycles : query_cycles;
        orbit_cubes #(.REGISTER_WRITES(ORBIT_CUBES==3 ? INPUT_REG : 0)) core(clk,s_axi_aresetn,dma ? dma_start : start && !build,base,edges,
            dma ? dma_on : {rule1,rule0},dma ? dma_off : {rule3,rule2},
            write_fire && !busy && write_word[9:3]==2 && byte_en==15,write_word[2:0],write_data,
            save_hit && !saved[14],saved[13:0],save_seed,
            core_busy,core_done,core_fault,answer,query_count,query_cycles);
    end else if(ORBIT_SPLIT)begin: split_orbits
        assign m_axi_arvalid=0,m_axi_araddr=0,m_axi_rready=0,search_outcome=0,orbit_count[63:32]=0;
        orbit_split #(.TERNARY(ORBIT_SPLIT>=2),.LANES(ORBIT_SPLIT==3 ? 4 : 1)) core(clk,s_axi_aresetn,start,base,{rule1,rule0},{rule3,rule2},{height,joins},
            write_fire && !busy && write_word[9:4]==1 && byte_en==15,write_word[3:0],write_data,
            write_fire && !busy && write_word[9] && byte_en==15,write_fire && !busy && write_word==34 && byte_en==15,write_word,
            busy,done,fault,answer,orbit_count[31:0],cycles,list_a,list_b,,);
    end else if(ORBIT_PIPE)begin: pipelined_orbits
        assign m_axi_arvalid=0,m_axi_araddr=0,m_axi_rready=0;
        orbit_pipe core(clk,s_axi_aresetn,start,base,edges,{rule1,rule0},{rule3,rule2},
            write_fire && !busy && write_word[9:4]==1 && byte_en==15,write_word[3:0],write_data,
            busy,done,fault,answer,orbit_count,cycles,search_outcome,,);
    end else if(WITNESS_INDEX) begin: indexed_search
        assign answer=0,search_outcome=0;
        wire dma=INDEX_DMA && height[0];
        wire dma_start,dma_busy,dma_done,dma_fault,dma_write;
        wire [6:0] dma_slot;
        wire [31:0] dma_pins;
        wire [5:0] dma_result;
        wire core_busy,core_done,core_fault;
        if(INDEX_DMA)begin
            witness_dma mover(clk,s_axi_aresetn,start,dma,joins,edges,core_done,core_fault,
                dma_start,dma_busy,dma_done,dma_fault,dma_write,dma_slot,dma_pins,dma_result,marginal_result,
                m_axi_araddr,m_axi_arvalid,m_axi_arready,m_axi_rdata,m_axi_rvalid,m_axi_rlast,m_axi_rresp,m_axi_rready,
                m_axi_awaddr,m_axi_awvalid,m_axi_awready,m_axi_wdata,m_axi_wvalid,m_axi_wlast,m_axi_wready,
                m_axi_bvalid,m_axi_bresp,m_axi_bready);
        end else begin
            assign m_axi_arvalid=0,m_axi_araddr=0,m_axi_rready=0;
            assign dma_start=0,dma_busy=0,dma_done=0,dma_fault=0,dma_write=0,dma_slot=0,dma_pins=0,dma_result=0;
        end
        assign busy=dma ? dma_busy : core_busy,done=dma ? dma_done : core_done,fault=dma ? dma_fault : core_fault;
        witness_index #(.FILTER(INDEX_FILTER),.CAM(INDEX_DMA)) core(clk,s_axi_aresetn,dma ? dma_start : start,base,edges,
            write_fire && !busy && write_word[9:4]==1 && byte_en==15,write_word[3:0],write_data,
            dma_busy ? dma_write : write_fire && !busy && write_word[9:7]==2 && byte_en==15,
            dma_busy ? dma_slot : write_word[6:0],dma_busy ? dma_pins : write_data,
            dma_busy ? dma_result : s_axi_araddr[7:2],marginal_result,core_busy,core_done,core_fault,cycles);
    end else if(FRONTIER) begin: frontier
        assign m_axi_arvalid=0,m_axi_araddr=0,m_axi_rready=0;
        if(SMALL_ORBIT) begin
          small_orbit core(clk,s_axi_aresetn,start,base,edges,{rule1,rule0},{rule3,rule2},
            write_fire && !busy && write_word[9:4]==1 && byte_en==15,write_word[3:0],write_data,
            busy,done,fault,answer,cycles,search_outcome);
        end else if(FARM) begin
          frontier_farm core(clk,s_axi_aresetn,start,base,edges,{rule1,rule0},{rule3,rule2},
            write_fire && !busy && write_word[9:4]==1 && byte_en==15,write_word[3:0],write_data,
            busy,done,fault,answer,cycles,search_outcome);
        end else begin
          frontier_core core(clk,s_axi_aresetn,start,base,edges,{rule1,rule0},{rule3,rule2},
            write_fire && !busy && write_word[9:4]==1 && byte_en==15,write_word[3:0],write_data,
            busy,done,fault,answer,cycles,search_outcome,1'b0);
        end
    end else if(MARGINAL) begin: marginal
        assign answer=0;
        marginal_core core(clk,s_axi_aresetn,start,base,edges[16:0],joins[7:0],height[8],height[9],single_mask,height[7:0],
            s_axi_araddr[9:2],marginal_result,busy,done,fault,cycles,m_axi_araddr,m_axi_arvalid,
            m_axi_arready,m_axi_rdata,m_axi_rvalid,m_axi_rlast,m_axi_rresp,m_axi_rready);
    end else if(SIGNATURE) begin: signature
        assign fault=0, m_axi_arvalid=0, m_axi_araddr=0, m_axi_rready=0;
        signature_core core(clk,s_axi_aresetn,start,base[1:0],base[2],
            {rule3[5:0],rule2,rule1,rule0},busy,done,answer,cycles);
    end else begin: transfer
      transfer_core #(.LAYERED(LAYERED),.SEAM(SEAM),.FAST(FAST),.INPUT_REG(INPUT_REG)) core(clk,s_axi_aresetn,start,base,edges[23:0],joins[23:0],height[6:0],
        busy,done,fault,answer,cycles,m_axi_araddr,m_axi_arvalid,m_axi_arready,
        m_axi_rdata,m_axi_rvalid,m_axi_rlast,m_axi_rresp,m_axi_rready,height[7],rule0[19:0],rule1[19:0]);
    end endgenerate
    always @(posedge clk) begin
        if (!s_axi_aresetn) begin
            aw_held<=0; w_held<=0; bvalid<=0; rvalid<=0; read_data<=0;
            base<=0; edges<=0; joins<=0; height<=0;
        end else begin
            if (s_axi_awready && s_axi_awvalid) begin aw_held<=1; write_word<=s_axi_awaddr[11:2]; end
            if (s_axi_wready && s_axi_wvalid) begin w_held<=1; write_data<=s_axi_wdata; byte_en<=s_axi_wstrb; end
            if (s_axi_bready) bvalid<=0;
            if (write_fire) begin
                aw_held<=0; w_held<=0; bvalid<=1;
                if(!busy) case(write_word)
                   2: base<=merge_bytes(base,write_data,byte_en);
                   3: edges<=merge_bytes(edges,write_data,byte_en);
                   4: joins<=merge_bytes(joins,write_data,byte_en);
                   5: height<=merge_bytes(height,write_data,byte_en);
                   9: rule0<=merge_bytes(rule0,write_data,byte_en);
                   10: rule1<=merge_bytes(rule1,write_data,byte_en);
                   11: rule2<=merge_bytes(rule2,write_data,byte_en);
                   12: rule3<=merge_bytes(rule3,write_data,byte_en);
                endcase
            end
            if (s_axi_rready) rvalid<=0;
            if (s_axi_arready && s_axi_arvalid) begin
                rvalid<=1;
                if((MARGINAL && s_axi_araddr[11:10]==1) || (WITNESS_INDEX && s_axi_araddr[11:8]==6)) read_data<=marginal_result;
                else case(s_axi_araddr[11:2])
                  0: read_data<=ORBIT_CUBES ? 32'h43554238 : ORBIT_SPLIT>=2 ? 32'h54524932 : ORBIT_SPLIT ? 32'h53504c32 : ORBIT_PIPE ? 32'h4f504936 : WITNESS_INDEX ? 32'h57495831 : SMALL_ORBIT ? 32'h4f524234 : FARM ? 32'h46524e38 : FRONTIER ? 32'h46524e31 : MARGINAL ? 32'h4D415232 : SIGNATURE ? 32'h53494731 : SEAM ? 32'h52545733 : LAYERED ? 32'h52545732 : 32'h52545731;
                  1: read_data<={29'b0,fault,done,busy};
                  6: read_data<=answer[31:0];
                  7: read_data<=answer[63:32];
                  8: read_data<=cycles;
                  13: read_data<=(FRONTIER || ORBIT_PIPE || ORBIT_CUBES==3) ? {30'd0,search_outcome}:0;
                  15: read_data<=(ORBIT_PIPE || ORBIT_CUBES) ? orbit_count[31:0] : 0;
                  32: read_data<=(ORBIT_PIPE || ORBIT_CUBES) ? orbit_count[63:32] : 0;
                  33: read_data<=(ORBIT_SPLIT || ORBIT_CUBES==3) ? {5'd0,list_b,5'd0,list_a}:0;
                  14: read_data<={30'd0,ORBIT_CUBES==3,(WITNESS_INDEX && INDEX_DMA) || ORBIT_CUBES>=2};
                  default: read_data<=0;
                endcase
            end
        end
    end
endmodule
