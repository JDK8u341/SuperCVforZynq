module tb;
    reg clk=0, resetn=0, start=0, h5=1;
    reg [2:0] pop=5;
    reg [1:0] target=0;
    reg [4:0] lane=0;
    reg [5:0] index=0;
    wire busy,done;
    wire [31:0] count,cycles,n,id,reps;
    wire [63:0] id_sum;
    p4_core core(clk,resetn,start,h5,pop,target,lane,index,busy,done,count,id_sum,cycles,n,id,reps);
    always #5 clk=~clk;
    integer loc, item;
    task run;
        input [31:0] expected;
        input [63:0] checksum;
        begin
            @(negedge clk); start=1; @(negedge clk); start=0;
            wait(done); @(negedge clk);
            $display("h5=%0d pop=%0d count=%0d sum=%0d cycles=%0d reps=%0d",h5,pop,count,id_sum,cycles,reps);
            if(count!==expected || id_sum!==checksum) $fatal(1,"aggregate mismatch");
            for(loc=0;loc<core.L;loc=loc+1) begin
                lane=loc; #1;
                for(item=0;item<n;item=item+1) begin
                    index=item; #1; $display("ID %0d",id);
                end
            end
        end
    endtask
    initial begin
        repeat(4) @(negedge clk);resetn=1; repeat(16) @(negedge clk);
        pop=1;run(0,0);
        pop=5;run(36,141439284);
        h5=0;pop=5;run(24,4415796);
        if($test$plusargs("dense")) begin pop=0;run(24,4415796);end
        $finish;
    end
endmodule
