// Width-compiled sparse transfer. Every invocation starts with the empty pair.
// Edge lists and reflection pairs are streamed over an AXI read master.
module transfer_core #(parameter LAYERED=0,SEAM=0,FAST=0,INPUT_REG=0)(input clk,resetn,start,input [31:0] base,input [23:0] edges,joins,
                     input [6:0] height, output reg busy,done,fault,
                     output reg [63:0] answer,output reg [31:0] cycles,
                     output reg [31:0] araddr,output arvalid,input arready,
                     input [63:0] rdata,input rvalid,rlast,input [1:0] rresp,output rready,
                     input reuse,input [19:0] required_on,required_off);
    localparam IDLE=0, BEGIN_PASS=1, READ=2, DRAIN=3;
    reg [1:0] state;
    reg [23:0] issue_left,receive_left;
    reg [2:0] outstanding;
    reg [6:0] step,half_steps;
    reg join_pass,bank,odd;
    reg cached;
    reg [3:0] drain;
    assign arvalid=(state==READ && issue_left!=0 && outstanding<4);
    assign rready=state==READ;
    wire request=arvalid && arready, beat=rready && rvalid;
    reg [63:0] captured_word;
    reg captured_valid;
    always @(posedge clk) begin
        captured_word<=rdata;
        captured_valid<=resetn && beat;
    end
    wire [63:0] word=INPUT_REG ? captured_word : rdata;
    wire accepted=INPUT_REG ? captured_valid : beat;
    reg [31:0] a0,b0,a1,b1;
    reg [14:0] dest;
    (* ram_style="block" *) reg [31:0] ping[0:32767],pong[0:32767];
    localparam PIPE=FAST ? 5 : 4;
    reg [PIPE-1:0] valid,last;
    reg [10:0] w0,w1;
    reg zero_a,zero_b;
    reg [31:0] left,right,sum,acc;
    reg [31:0] ll,lh,hl,hh;
    reg [63:0] outer,product;
    wire [31:0] src_a=step==0 ? {31'd0,zero_a} : bank ? a1 : a0;
    wire [31:0] src_b=step==0 ? {31'd0,zero_b} : (bank^(join_pass && odd)) ? b1 : b0;
    wire write_value=valid[PIPE-1] && last[PIPE-1] && !join_pass;
    wire [31:0] total=acc+sum;
    wire wr_ping=write_value && bank,wr_pong=write_value && !bank;
    wire [14:0] addr_ping=wr_ping ? dest : word[14:0];
    wire [14:0] addr_pong=wr_pong ? dest : word[14:0];
    generate if(FAST) begin: dual_port
      wire [31:0] qa0,qb0,qa1,qb1;
      transfer_bank first(clk,wr_ping,addr_ping,word[46:32],total,qa0,qb0);
      transfer_bank second(clk,wr_pong,addr_pong,word[46:32],total,qa1,qb1);
      always @* begin a0=qa0;b0=qb0;a1=qa1;b1=qb1; end
    end else begin
      always @(posedge clk) begin
        if (wr_ping) ping[dest]<=total;
        else a0<=ping[rdata[14:0]];
        b0<=ping[rdata[46:32]];
        if (write_value && !bank) pong[dest]<=total;
        else a1<=pong[rdata[14:0]];
        b1<=pong[rdata[46:32]];
      end
    end endgenerate
    reg [31:0] partial;
    reg [63:0] cross_term;
    generate if(FAST) begin: pipelined_dsp
        reg [31:0] a,b;
        reg [10:0] wa,wb;
        reg [26:0] al,bl;
        reg [15:0] ah,bh;
        always @(posedge clk) begin
            a<=src_a; b<=src_b; wa<=w0; wb<=w1;
            al<=a[15:0]*wa; ah<=a[31:16]*wa;
            bl<=b[15:0]*wb; bh<=b[31:16]*wb;
            left<=al+{ah,16'b0}; right<=bl+{bh,16'b0};
            sum<=left+right;
            ll<=a[15:0]*b[15:0]; lh<=a[15:0]*b[31:16];
            hl<=a[31:16]*b[15:0]; hh<=a[31:16]*b[31:16];
        end
    end else begin
        always @(posedge clk) begin
            left<=src_a*w0; right<=src_b*w1;
            partial<=left+right; sum<=partial;
            ll<=src_a[15:0]*src_b[15:0]; lh<=src_a[15:0]*src_b[31:16];
            hl<=src_a[31:16]*src_b[15:0]; hh<=src_a[31:16]*src_b[31:16];
        end
    end endgenerate
    always @(posedge clk) begin
        valid<={valid[PIPE-2:0],accepted && !word[62]};
        last<={last[PIPE-2:0],word[63]};
        w0<=word[25:15]; w1<=word[57:47];
        zero_a<=word[14:0]==0; zero_b<=word[46:32]==0;
        outer<={hh,ll}; product<=outer+cross_term;
        if (!resetn) valid<=0;
    end
    reg [PIPE-1:0] matched;
    wire [19:0] cells={word[24:15],word[56:47]};
    always @(posedge clk) matched<={matched[PIPE-2:0],((cells & required_on)==required_on && !(|(cells & required_off)))};
    always @(posedge clk) cross_term<=({1'b0,lh}+{1'b0,hl})<<16;
    always @(posedge clk) begin
        if (!resetn) begin
            state<=IDLE; busy<=0; done<=0; fault<=0; cycles<=0; answer<=0;
            join_pass<=0; bank<=0; step<=0; odd<=0; acc<=0; dest<=0; cached<=0;
        end else begin
            if(busy) cycles<=cycles+1'b1;
            if(valid[PIPE-1] && !join_pass) begin
                if (last[PIPE-1]) begin acc<=0; dest<=dest+1'b1; end
                else acc<=total;
            end
            if(valid[PIPE-1] && join_pass && (!SEAM || matched[PIPE-1])) answer<=answer+product;
            case(state)
              IDLE: if(start) begin
                  busy<=1; done<=0; fault<=0; cycles<=0; answer<=0;
                  if(!SEAM || !reuse) begin step<=0; bank<=0; join_pass<=0; cached<=0; end
                  odd<=height[0];
                  half_steps<=(height+7'd3)>>1; state<=BEGIN_PASS;
                  if(SEAM && reuse && !cached) begin busy<=0; done<=1; fault<=1; state<=IDLE; end
              end
              BEGIN_PASS: begin
                  araddr<=join_pass ? base+({8'd0,edges}<<3) : base;
                  issue_left<=LAYERED ? edges+joins : join_pass ? joins : edges;
                  receive_left<=LAYERED ? edges+joins : join_pass ? joins : edges;
                  outstanding<=0; acc<=0; dest<=0; state<=READ;
              end
              READ: begin
                  if(request) begin araddr<=araddr+128; issue_left<=issue_left-16; end
                  case({request,beat && rlast})
                    2'b10: outstanding<=outstanding+1'b1;
                    2'b01: outstanding<=outstanding-1'b1;
                  endcase
                  if(beat) begin
                      receive_left<=receive_left-1'b1;
                      if(rresp!=0 || rlast!=(receive_left[3:0]==1)) fault<=1;
                      if(receive_left==1 || (LAYERED && rdata[60])) begin drain<=5+INPUT_REG; state<=DRAIN; end
                  end
              end
              DRAIN: if(drain!=0) drain<=drain-1'b1;
                     else if(join_pass) begin busy<=0; done<=1; cached<=!fault; state<=IDLE; end
                     else begin
                         step<=step+1'b1; bank<=!bank;
                         join_pass<=step+1'b1==half_steps;
                         // Outstanding bursts remain queued across a layer boundary.
                         // Keep RREADY low until the final destination write has retired.
                         acc<=0; dest<=0; state<=LAYERED ? READ : BEGIN_PASS;
                     end
            endcase
        end
    end
endmodule

// Both read ports have exactly one cycle of latency. Port A writes the
// inactive bank. The common-clock XPM explicitly fixes port and write modes.
module transfer_bank(input clk,we,input [14:0] a,b,input [31:0] data,output [31:0] qa,qb);
`ifdef SYNTHESIS
    xpm_memory_tdpram #(
      .ADDR_WIDTH_A(15),.ADDR_WIDTH_B(15),.AUTO_SLEEP_TIME(0),
      .BYTE_WRITE_WIDTH_A(32),.BYTE_WRITE_WIDTH_B(32),.CLOCKING_MODE("common_clock"),
      .ECC_MODE("no_ecc"),.MEMORY_INIT_FILE("none"),.MEMORY_INIT_PARAM("0"),
      .MEMORY_PRIMITIVE("block"),.MEMORY_SIZE(1048576),.READ_DATA_WIDTH_A(32),
      .READ_DATA_WIDTH_B(32),.READ_LATENCY_A(1),.READ_LATENCY_B(1),
      .READ_RESET_VALUE_A("0"),.READ_RESET_VALUE_B("0"),.RST_MODE_A("SYNC"),.RST_MODE_B("SYNC"),
      .USE_MEM_INIT(0),.WRITE_DATA_WIDTH_A(32),.WRITE_DATA_WIDTH_B(32),
      .WRITE_MODE_A("no_change"),.WRITE_MODE_B("no_change")
    ) mem(.clka(clk),.clkb(clk),.ena(1'b1),.enb(1'b1),.addra(a),.addrb(b),
          .wea(we),.web(1'b0),.dina(data),.dinb(32'd0),.douta(qa),.doutb(qb),
          .rsta(1'b0),.rstb(1'b0),.regcea(1'b1),.regceb(1'b1),.sleep(1'b0),
          .injectsbiterra(1'b0),.injectdbiterra(1'b0),.injectsbiterrb(1'b0),.injectdbiterrb(1'b0));
`else
    reg [31:0] mem[0:32767],ra,rb;
    always @(posedge clk) begin
        if(we) mem[a]<=data; else ra<=mem[a];
        rb<=mem[b];
    end
    assign qa=ra,qb=rb;
`endif
endmodule
