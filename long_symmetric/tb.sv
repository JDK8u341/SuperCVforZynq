module tb;
    reg clk=0,reset=1,start=0,abort_run=0,capture=1,ack=0;
    reg [25:0] limit;
    reg [15:0] horizon;
    wire done,paused;
    wire [25:0] seed;
    wire [31:0] hits;
    wire [63:0] sum;
    `ifdef D4
    long_lane #(.LANE(7),.LANES(32),.LAST_CLASS(42),.LAST_FREE(7)) dut(.*);
    `else
    long_lane #(.LANE(7),.LANES(32),.LAST_TRIANGLE(31)) dut(.*);
    `endif
    always #1 clk=~clk;
    integer f, raw, timeout, items=0, want=0, i, seen;
    integer expected[0:2751];
    reg [63:0] wanted_sum=0;
    initial begin
        f=$fopen("wanted.txt","r");
        if(!f || $fscanf(f,"%d%d",limit,horizon)!=2) $fatal;
        while($fscanf(f,"%d",raw)==1) begin expected[want]=raw; wanted_sum=wanted_sum+raw; want=want+1; end
        $fclose(f);
        repeat(2) @(negedge clk);
        reset=0; start=1; @(negedge clk); start=0;
        for(timeout=0; !done && timeout<100000; timeout=timeout+1) begin
            ack=paused;
            if(paused) begin
                seen=0;
                for(i=0;i<want;i=i+1) if(expected[i]==seed) begin expected[i]=-1; seen=1; end
                if(!seen) $fatal(1,"unexpected or duplicate seed %0d",seed);
                items=items+1;
            end
            @(negedge clk);
        end
        if(!done || items!=want || hits!=want || sum!=wanted_sum)
            $fatal(1,"done=%d items=%d expected=%d hits=%d sum=%d",done,items,want,hits,sum);
        $display("OK: horizon=%d limit=%d hits=%d checksum=%d",horizon,limit,hits,sum);
        $finish;
    end
endmodule
