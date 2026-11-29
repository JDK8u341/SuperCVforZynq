module tb #(parameter FILTER=1,parameter CAM=0);
    reg clk=0,resetn=0,start=0,rule_we=0,query_we=0;
    always #5 clk=~clk;
    reg [31:0] mode,count,rule_data,query_data;
    reg [3:0] rule_addr;
    reg [6:0] query_addr;
    reg [5:0] result_addr;
    wire [31:0] result,cycles;
    wire busy,done,fault;
    witness_index #(.FILTER(FILTER),.CAM(CAM)) dut(clk,resetn,start,mode,count,
        rule_we,rule_addr,rule_data,query_we,query_addr,query_data,result_addr,result,
        busy,done,fault,cycles);
    reg [31:0] lut[0:15],pins[0:127];
    reg [15:0] expected[0:127];
    integer i,n;
    string path;
    task submit;
        input [31:0] jobs;
        input expect_fault;
        begin
            count=jobs;start=1;@(negedge clk);start=0;
            while(!done)@(negedge clk);
            if(fault!==expect_fault)$fatal(1,"submission failure");
        end
    endtask
    initial begin
        if(!$value$plusargs("mode=%h",mode) || !$value$plusargs("dir=%s",path) ||
           !$value$plusargs("n=%d",n))$fatal;
        $readmemh({path,"/rule.hex"},lut);
        $readmemh({path,"/pins.hex"},pins,0,n-1);
        $readmemh({path,"/expect.hex"},expected,0,n-1);
        repeat(2)@(negedge clk);resetn=1;
        for(i=0;i<16;i=i+1)begin rule_we=1;rule_addr=i;rule_data=lut[i];@(negedge clk);end
        rule_we=0;
        submit(1,1);
        submit(0,0);
        for(i=0;i<n;i=i+1)begin query_we=1;query_addr=i;query_data=pins[i];@(negedge clk);end
        query_we=0;submit(n,0);
        for(i=0;i<n;i=i+1)begin
            result_addr=i/2;@(negedge clk);
            if((i%2 ? result[31:16] : result[15:0])!==expected[i])$fatal(1,"bad seed %d",i);
        end
        rule_we=1;rule_addr=0;rule_data=lut[0];@(negedge clk);rule_we=0;
        submit(n,1);
        $display("PASS");$finish;
    end
    initial begin repeat(1000000)@(negedge clk);$fatal(1,"timeout");end
endmodule
