`timescale 1ns/1ns
module tb_lane;
    reg clk=0,reset=1,start=0,abort_run=0,capture=0,ack=0;
    reg [25:0] limit;
    reg [15:0] horizon;
    wire done,paused;
    wire [25:0] seed;
    wire [31:0] hits;
    wire [63:0] sum;
    long_lane #(.LANES(1)) dut(.*);
    always #1 clk=~clk;
    integer count,timepoint,expected,sum_ids,timeout,seen;
    initial begin
        if(!$value$plusargs("count=%d",count) || !$value$plusargs("time=%d",timepoint)
            || !$value$plusargs("hits=%d",expected) || !$value$plusargs("sum=%d",sum_ids)) $fatal;
        limit=count; horizon=timepoint; capture=$test$plusargs("capture");
        repeat(2) @(negedge clk);
        reset=0; start=1; @(negedge clk); start=0; seen=0;
        for(timeout=0; !done && timeout<count*(timepoint+14)+100; timeout=timeout+1) begin
            ack=paused;
            if(paused) seen=seen+1;
            @(negedge clk);
        end
        if(!done || hits!=expected || sum!=sum_ids || (capture && seen!=hits))
            $fatal(1,"count=%d T=%d hits=%d sum=%d seen=%d",count,timepoint,hits,sum,seen);
        $display("OK, %0d seeds T=%0d hits=%0d sum=%0d",count,timepoint,hits,sum);
        $finish;
    end
endmodule
