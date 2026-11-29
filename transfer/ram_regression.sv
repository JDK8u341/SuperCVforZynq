`timescale 1ns/1ps
// Link against Vivado's functional netlist for the transfer_search_0 IP.
// Two consecutive writes must retain their distinct destination addresses.
module ram_regression;
    reg clk=0,resetn=0,awvalid=0,wvalid=0,arvalid=0;
    always #4 clk=~clk;
    reg [11:0] awaddr=0,araddr=0;
    reg [31:0] wdata=0;
    wire [31:0] value,address;
    wire bvalid,request,ready;
    reg [63:0] memory[0:47];
    reg [31:0] queue[0:7];
    reg [2:0] head=0,tail=0;
    reg [3:0] index=0;

    system_transfer_search_0_0 dut(
        .s_axi_aclk(clk),.s_axi_aresetn(resetn),.s_axi_awaddr(awaddr),.s_axi_awvalid(awvalid),
        .s_axi_awprot(3'd0),.s_axi_wdata(wdata),.s_axi_wvalid(wvalid),.s_axi_wstrb(4'hf),
        .s_axi_bvalid(bvalid),.s_axi_bready(1'b1),.s_axi_araddr(araddr),.s_axi_arvalid(arvalid),
        .s_axi_arprot(3'd0),.s_axi_rdata(value),.s_axi_rready(1'b1),.m_axi_araddr(address),
        .m_axi_arready(1'b1),.m_axi_arvalid(request),.m_axi_rdata(memory[queue[head]+index]),
        .m_axi_rvalid(head!=tail),.m_axi_rlast(index==15),.m_axi_rresp(2'b0),.m_axi_rready(ready));
    always @(posedge clk) begin
        if(request) begin queue[tail]<=address>>3;tail<=tail+1'b1;end
        if(ready && head!=tail) begin
            index<=index+1'b1;
            if(index==15) head<=head+1'b1;
        end
    end
    task write(input [11:0] address,input [31:0] data);
        begin
            @(negedge clk);awaddr=address;wdata=data;awvalid=1;wvalid=1;
            @(negedge clk);awvalid=0;wvalid=0;
            wait(bvalid);@(negedge clk);
        end
    endtask
    integer i;
    initial begin
        for(i=0;i<48;i=i+1) memory[i]=64'h4000000000000000;
        // First frontier [1,2]. Double it in the second layer, then square
        // frontier[1] using both physical read ports.
        memory[0]=64'h8000000000008000;memory[1]=64'h8000000000010000;
        memory[15]=64'h5000000000000000;
        memory[16]=64'h8000000000010000;memory[17]=64'h8000000000010001;
        memory[31]=64'h5000000000000000;memory[32]=64'h0000000100000001;
        #200;@(negedge clk);resetn=1;
        write(8,0);write(12,32);write(16,16);write(20,2);write(4,1);
        repeat(180) @(negedge clk);
        araddr=24;arvalid=1;@(negedge clk);arvalid=0;
        if(value!==32'd16)$fatal(1,"expected 16, read %d",value);
        $display("Distinct-address RAM regression passed");
        $finish;
    end
endmodule
