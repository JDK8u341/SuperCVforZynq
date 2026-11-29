module signature_tb;
    reg clk=0,resetn=0,start=0,statorless=0;
    reg [1:0] mode=0;
    reg [101:0] flips=0;
    wire busy,done;
    wire [63:0] answer;
    wire [31:0] cycles;
    signature_core dut(clk,resetn,start,mode,statorless,flips,busy,done,answer,cycles);
    always #5 clk=!clk;
    string file_name;
    integer fd,fields,checked=0,watchdog;
    reg [63:0] expected;
    initial begin
        if(!$value$plusargs("queries=%s",file_name)) $fatal;
        fd=$fopen(file_name,"r");
        repeat(2) @(negedge clk);
        resetn=1;
        while(!$feof(fd)) begin
            fields=$fscanf(fd,"%h %d %d %d",flips,mode,statorless,expected);
            if(fields==4) begin
                start=1;
                @(negedge clk);
                start=0;
                for(watchdog=0; !done && watchdog<512; watchdog=watchdog+1) @(negedge clk);
                if(!done || answer!==expected)
                    $fatal(1,"case %d expected %d, got %d",checked,expected,answer);
                checked=checked+1;
            end
        end
        if(checked<16) $fatal;
        $display("%0d rule-changing RTL queries passed",checked);
        $finish;
    end
endmodule
