module tb #(parameter FARM=0);
    reg clk=0,resetn=0,start=0,we=0;
    always #5 clk=~clk;
    reg [31:0] cfg,budget,data;
    reg [3:0] addr;
    reg [63:0] on_mask,off_mask;
    wire busy,done,fault;
    wire [1:0] outcome;
    wire [31:0] cycles;
    wire [63:0] seed;
    reg [31:0] lut[0:15];
    reg [1023:0] filename;
    integer i,limit,visited;
    generate if(FARM==2)begin
        small_orbit dut(clk,resetn,start,cfg,budget,on_mask,off_mask,we,addr,data,
                        busy,done,fault,seed,cycles,outcome);
    end else if(FARM)begin
        frontier_farm dut(clk,resetn,start,cfg,budget,on_mask,off_mask,we,addr,data,
                          busy,done,fault,seed,cycles,outcome);
    end else begin
        frontier_core dut(clk,resetn,start,cfg,budget,on_mask,off_mask,we,addr,data,
                          busy,done,fault,seed,cycles,outcome,1'b0);
    end endgenerate
    initial begin
        if(!$value$plusargs("file=%s",filename) || !$value$plusargs("cfg=%h",cfg)
           || !$value$plusargs("on=%h",on_mask) || !$value$plusargs("off=%h",off_mask)
           || !$value$plusargs("budget=%d",budget)) $fatal;
        $readmemh(filename,lut);
        repeat(2) @(negedge clk);
        resetn=1;
        for(i=0;i<16;i=i+1) begin we=1;addr=i;data=lut[i];@(negedge clk);end
        we=0;visited=0;
        forever begin
            start=1;@(negedge clk);start=0;
            while(!done) @(negedge clk);
            if(fault) $fatal;
            visited=visited+cycles;
            if(visited>20000000) $fatal;
            if(outcome==0)begin $display("DONE %d",visited);$finish;end
            if(outcome==1)$display("MATCH %016h",seed);
            cfg=cfg|65536;
        end
    end
endmodule
