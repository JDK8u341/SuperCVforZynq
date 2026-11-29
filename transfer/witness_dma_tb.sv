// Exercise channel stalls and address/data independence with a deterministic
// mock search core. All burst addresses and every requested result are checked.
module dma_tb;
    reg clk=0,resetn=0,start=0;
    always #5 clk=~clk;
    reg [31:0] base=32'h802000,count;
    reg core_done=0,core_fault=0;
    wire core_start,busy,done,fault,qwe,arvalid,rready,awvalid,wvalid,wlast,bready;
    wire [6:0] qa;
    wire [5:0] ra;
    wire [31:0] qd,araddr,awaddr;
    wire [63:0] wdata;
    reg [31:0] queries[0:127],memory[0:191];
    reg [15:0] seeds[0:127];
    wire [31:0] result={seeds[{ra,1'b1}],seeds[{ra,1'b0}]};
    reg arready,awready,wready,rvalid,rlast,bvalid;
    reg [63:0] rdata;
    reg [1:0] rresp,bresp;
    witness_dma dut(clk,resetn,start,1'b1,base,count,core_done,core_fault,
        core_start,busy,done,fault,qwe,qa,qd,ra,result,araddr,arvalid,arready,rdata,
        rvalid,rlast,rresp,rready,awaddr,awvalid,awready,wdata,wvalid,wlast,wready,bvalid,bresp,bready);
    integer rbase,rbeat,rburst,wbase,wbeat,wburst,i,j,round,delay_core,rr,ww;
    reg reading,have_address,have_data;
    reg [63:0] writes[0:15];
    reg [31:0] rng=32'h91ae409;
    always @(posedge clk)begin
        if(qwe)queries[qa]<=qd;
        if(core_start)begin
            core_done<=0;delay_core=4;
            for(j=0;j<count;j=j+1)begin
                if(queries[j]!==memory[j])$fatal(1,"bad query");
                seeds[j]<=queries[j][15:0]^queries[j][31:16];
            end
        end else if(delay_core>0)begin delay_core=delay_core-1;if(delay_core==0)core_done<=1;end
        if(arvalid && arready)begin
            if(reading || araddr!==base+128*rburst)$fatal(1,"bad AR");
            reading=1;rbase=(araddr-base)/4;rbeat=0;rburst=rburst+1;
        end
        if(rvalid && rready)begin
            if(rlast)reading=0;
            rbeat=rbeat+1;rvalid<=0;
        end
        if(awvalid && awready)begin
            if(have_address || awaddr!==base+512+128*wburst)$fatal(1,"bad AW");
            have_address=1;wbase=(awaddr-base)/4;
        end
        if(wvalid && wready)begin
            if(wlast!==(wbeat==15))$fatal(1,"bad WLAST");
            writes[wbeat]=wdata;wbeat=wbeat+1;
            if(wlast)have_data=1;
        end
        if(have_address && have_data && !bvalid)begin
            for(j=0;j<16;j=j+1){memory[wbase+2*j+1],memory[wbase+2*j]}=writes[j];
            bvalid<=1;
        end
        if(bvalid && bready)begin
            bvalid<=0;have_address=0;have_data=0;wbeat=0;wburst=wburst+1;
        end
    end
    always @(negedge clk)begin
        rng=rng*1664525+1013904223;
        arready=rng[29];awready=rng[28];wready=rng[27];
        if(reading && !rvalid && rng[26])begin
            rvalid=1;rdata={memory[rbase+2*rbeat+1],memory[rbase+2*rbeat]};
            rlast=rbeat==15;rresp=rr && rbeat==4 ? 2 : 0;
        end
        bresp=ww ? 2 : 0;
    end
    task run;
        input integer n,expect_fault;
        begin
            count=n;rburst=0;wburst=0;
            for(i=0;i<192;i=i+1)memory[i]=$random;
            @(negedge clk);start=1;@(negedge clk);start=0;
            while(!done)@(negedge clk);
            if(busy || fault!==expect_fault[0])$fatal(1,"bad status %d",n);
            if(!fault)begin
                if(rburst!=(n+31)/32 || wburst!=(n+63)/64)$fatal(1,"burst count");
                for(i=0;i<n;i=i+1)begin
                    if(memory[128+i/2][16*(i%2)+:16] !== (memory[i][15:0]^memory[i][31:16]))
                        $fatal(1,"bad result %d %d",n,i);
                end
            end
        end
    endtask
    initial begin
        arready=0;awready=0;wready=0;rvalid=0;bvalid=0;reading=0;have_data=0;have_address=0;
        wbeat=0;rr=0;ww=0;delay_core=0;
        repeat(2)@(negedge clk);resetn=1;
        for(round=1;round<=128;round=round+1)run(round,0);
        rr=1;run(100,1);rr=0;ww=1;run(100,1);ww=0;
        core_fault=1;run(77,1);core_fault=0;run(0,1);run(129,1);
        base=base+8;run(4,1);base=base-8;run(128,0);
        $display("PASS 128 sizes, stalls, bus faults, invalid commands and recovery");$finish;
    end
    initial begin repeat(200000)@(negedge clk);$fatal(1,"timeout");end
endmodule
