module tb #(parameter LAYERED=0,FAST=0,INPUT_REG=0);
    reg clk=0,resetn=0,start=0; always #5 clk=~clk;
    reg [63:0] mem[0:524287];
    integer nedge,njoin,h,elapsed=0;
    reg [63:0] expected; reg [1023:0] filename;
    wire busy,done,fault; wire [63:0] result; wire [31:0] cycles,addr;
    wire request,ready; reg [31:0] queue[0:7]; reg [2:0] wr=0,rd=0;
    reg [3:0] index=0;
    wire accept=elapsed%7!=1;
    wire valid=wr!=rd && elapsed%5!=2;
    wire [63:0] data=mem[queue[rd]+index];
    transfer_core #(.LAYERED(LAYERED),.FAST(FAST),.INPUT_REG(INPUT_REG)) dut(clk,resetn,start,32'd0,nedge[23:0],njoin[23:0],h[6:0],
        busy,done,fault,result,cycles,addr,request,accept,data,valid,index==15,2'b0,ready,1'b0,20'd0,20'd0);
    always @(posedge clk) begin
        elapsed<=elapsed+1;
        if(request && accept) begin queue[wr]<=addr>>3;wr<=wr+1'b1;end
        if(valid && ready) begin index<=index+1'b1;if(index==15) rd<=rd+1'b1;end
        if(elapsed>10000000) $fatal(1,"timeout");
    end
    initial begin
        if(!$value$plusargs("file=%s",filename) || !$value$plusargs("edges=%d",nedge) ||
           !$value$plusargs("joins=%d",njoin) || !$value$plusargs("height=%d",h) ||
           !$value$plusargs("expect=%h",expected)) $fatal(1,"missing arguments");
        $readmemh(filename,mem,0,nedge+njoin-1);
        repeat(4) @(negedge clk);resetn=1;
        repeat(2) begin
            @(negedge clk);start=1;@(negedge clk);start=0;
            wait(done);@(negedge clk);
            if(fault || result!==expected) $fatal(1,"result=%h expected=%h",result,expected);
        end
        $display("PASS h=%d count=%d active=%d",h,result,cycles);$finish;
    end
endmodule
