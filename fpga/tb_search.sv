`timescale 1ns/1ps
// Run with Icarus: iverilog -g2012 -s tb_search -o tb life_{lane,search}.v tb_search.sv
module tb_search #(parameter integer LANES=4, parameter integer FAST_SCAN=0, parameter integer PRIMITIVE=0);
    reg clk=0, rst_n=0;
    always #5 clk=~clk;
    reg [11:0] awaddr, araddr;
    reg awvalid=0, wvalid=0, bready=0, arvalid=0, rready=0;
    reg [31:0] wdata;
    reg [3:0] wstrb=15;
    wire awready,wready,bvalid,arready,rvalid;
    wire [31:0] rdata;
    integer bus_writes=0, runs=0, checks=0;
    reg request_primitive=0;
    reg [255:0] fixed_tile, must_live, must_dead;
    life_search #(.LANES(LANES),.FAST_SCAN(FAST_SCAN),.PRIMITIVE(PRIMITIVE)) dut(
       .s_axi_aclk(clk),.s_axi_aresetn(rst_n),
       .s_axi_awaddr(awaddr),.s_axi_awprot(3'b0),.s_axi_awvalid(awvalid),.s_axi_awready(awready),
       .s_axi_wdata(wdata),.s_axi_wstrb(wstrb),.s_axi_wvalid(wvalid),.s_axi_wready(wready),
       .s_axi_bready(bready),.s_axi_bvalid(bvalid),.s_axi_bresp(),
       .s_axi_araddr(araddr),.s_axi_arprot(3'b0),.s_axi_arvalid(arvalid),.s_axi_arready(arready),
       .s_axi_rdata(rdata),.s_axi_rvalid(rvalid),.s_axi_rready(rready),.s_axi_rresp());

    task automatic wr(input integer address,input reg [31:0] value);
        begin
            // Exercise AW-first, W-first and simultaneous arrival, plus stalled B.
            fork
                begin
                    repeat(bus_writes%3) @(negedge clk);
                    @(negedge clk); awaddr=address; awvalid=1;
                    do @(posedge clk); while(!awready);
                    @(negedge clk); awvalid=0;
                end
                begin
                    repeat((2-bus_writes%3)%3) @(negedge clk);
                    @(negedge clk); wdata=value; wvalid=1;
                    do @(posedge clk); while(!wready);
                    @(negedge clk); wvalid=0;
                end
            join
            repeat(bus_writes%2) @(negedge clk);
            bready=1;
            do @(posedge clk); while(!bvalid);
            @(negedge clk); bready=0; bus_writes=bus_writes+1;
        end
    endtask
    task automatic rd(input integer address,output reg [31:0] value);
        begin
            @(negedge clk); araddr=address; arvalid=1;
            do @(posedge clk); while(!arready);
            @(negedge clk); arvalid=0; rready=1;
            do @(posedge clk); while(!rvalid);
            value=rdata;
            @(negedge clk); rready=0;
        end
    endtask
    function automatic [255:0] step(input reg [255:0] b);
        integer x,y,i,j,n;
        begin
            for(y=0;y<16;y=y+1) for(x=0;x<16;x=x+1) begin
                n=0;
                for(j=-1;j<=1;j=j+1) for(i=-1;i<=1;i=i+1)
                    if ((i!=0 || j!=0) && x+i>=0 && x+i<16 && y+j>=0 && y+j<16)
                        n=n+b[16*(y+j)+x+i];
                step[16*y+x]=(n==3)||(n==2 && b[16*y+x]);
            end
        end
    endfunction
    function automatic bit reference_match(input reg [24:0] seed,input integer t,p,sx,sy,lo,hi);
        reg [255:0] b,target;
        integer x,y,k,pop;
        bit valid;
        begin
            b=fixed_tile; valid=1; target=0;
            for(y=0;y<5;y=y+1) for(x=0;x<5;x=x+1)
                b[16*(y+5)+x+5]=b[16*(y+5)+x+5] | seed[y*5+x];
            for(k=0;k<=t+p;k=k+1) begin
                for(x=0;x<16;x=x+1)
                    if(b[x] || b[240+x] || b[16*x] || b[16*x+15]) valid=0;
                if(k==t) begin
                    pop=$countones(b);
                    valid=valid && pop>=lo && pop<=hi && (b&must_live)==must_live && (b&must_dead)==0;
                    for(y=0;y<16;y=y+1) for(x=0;x<16;x=x+1)
                        if(x+sx>=0 && x+sx<16 && y+sy>=0 && y+sy<16)
                            target[16*(y+sy)+x+sx]=b[16*y+x];
                end
                if(PRIMITIVE && request_primitive && sx==0 && sy==0 &&
                   k>t && k<t+p && b==target) valid=0;
                if(k<t+p) b=step(b);
            end
            reference_match=valid && (p==0 || b==target);
        end
    endfunction
    task automatic upload_templates;
        integer i;
        begin
            for(i=0;i<8;i=i+1) begin
                wr('h40+4*i,fixed_tile[32*i+:32]);
                wr('h60+4*i,must_live[32*i+:32]);
                wr('h80+4*i,must_dead[32*i+:32]);
            end
        end
    endtask
    task automatic trial(input reg [24:0] first,input integer n,stride,t,p,sx,sy,lo,hi,
                         input reg [24:0] mask,input bit count_only,input integer known_hits);
        reg [31:0] status,group_base,hit_mask,value;
        reg [24:0] seed;
        bit [127:0] expected,seen;
        integer i,j,k,expected_hits,clocks;
        begin
            expected=0; seen=0; expected_hits=0;
            for(i=0;i<n;i=i+1) begin
                seed=(first+i*stride)&mask;
                expected[i]=reference_match(seed,t,p,sx,sy,lo,hi);
                expected_hits=expected_hits+expected[i];
            end
            if(known_hits>=0 && known_hits!=expected_hits) $fatal(1,"broken test fixture trial %0d",runs);
            wr(8,first); wr(12,n); wr(16,stride); wr(20,mask); wr(24,(p<<16)|t);
            wr(28,(hi<<16)|lo); wr(32,(request_primitive<<5)|(count_only<<4)|((sy&3)<<2)|(sx&3)); wr(4,1);
            status=0; k=0;
            while(!(status&4)) begin
                rd(4,status);
                if(status&2) begin
                    if(count_only) $fatal(1,"unexpected pause");
                    rd('h24,group_base); rd('h28,hit_mask);
                    for(j=0;j<LANES;j=j+1) if(hit_mask[j]) begin
                        while(k<n && !expected[k]) k=k+1;
                        if(k>=n || ((group_base+j*stride)&'h1ffffff)!=((first+k*stride)&'h1ffffff))
                            $fatal(1,"wrong reported seed trial %0d idx %0d",runs,k);
                        seen[k]=1; k=k+1;
                    end
                    // A held report must survive more than an AXI roundtrip.
                    repeat(8) @(posedge clk);
                    rd('h28,value); if(value!==hit_mask) $fatal(1,"unstable report");
                    wr(4,2);
                end
            end
            if(!count_only && seen!==expected) $fatal(1,"incomplete seed reports");
            rd('h30,value);
            if(value!==expected_hits) $fatal(1,"hit mismatch trial %0d: got %0d expected %0d",runs,value,expected_hits);
            rd('h2c,value); if(value!==n) $fatal(1,"processed mismatch");
            clocks=((n+LANES-1)/LANES)*(7+t+(p>3?p-3:0));
            if (FAST_SCAN && n!=0) clocks=(count_only ? 2 : 1)+
                ((n+LANES-1)/LANES)*((count_only ? 4 : 5)+t+(p>3?p-3:0));
            rd('h34,value); if(value!==clocks) $fatal(1,"clock mismatch %0d %0d",value,clocks);
            runs=runs+1; checks=checks+n;
        end
    endtask

    integer i;
    reg [31:0] id;
    reg [24:0] glider;
    reg rule_load=0, rule_evolve=0;
    reg [255:0] rule_board=0;
    life_lane rule_tile(
        .clk(clk),.load_tile(rule_load),.evolve(rule_evolve),
        .capture(1'b0),.sum_rows(1'b0),.qualify(1'b0),
        .seed(25'b0),.fixed_tile(rule_board),.must_live(256'b0),.must_dead(256'b0),
        .dx(2'b0),.dy(2'b0),.pop_min(9'b0),.pop_max(9'd256),.check_reference(1'b0),
        .observe_early(1'b0),.matched());
    task automatic all_neighborhoods;
        integer group_idx, index, x, y, k, value;
        reg [255:0] expectation;
        begin
            // Sixteen independently seeded 3x3 neighborhoods in the interior.
            // A compact tile records exterior births in its invalid flag.
            for(group_idx=0;group_idx<32;group_idx=group_idx+1) begin
                @(negedge clk); rule_board=0;
                for(index=0;index<16;index=index+1) begin
                    x=1+(index%4)*3; y=1+(index/4)*3; value=16*group_idx+index;
                    for(k=0;k<9;k=k+1)
                        rule_board[16*(y+k/3)+x+k%3]=(value>>k)&1;
                end
                expectation=step(rule_board);
                rule_load=1; @(negedge clk); rule_load=0; rule_evolve=1;
                @(negedge clk); rule_evolve=0;
                if(rule_tile.tile!==(expectation & ~rule_tile.EDGE) ||
                   rule_tile.touched_edge!== (|(expectation & rule_tile.EDGE)))
                    $fatal(1,"neighborhood group %0d",group_idx);
            end
        end
    endtask
    initial begin
        repeat(4) @(negedge clk); rst_n=1;
        all_neighborhoods;
        rd(0,id); if(id!==32'h4c494631) $fatal(1,"bad ID");
        rd('ha0,id); if(id!==(FAST_SCAN+2*PRIMITIVE)) $fatal(1,"capabilities");
        // Byte strobes merge into the original contents.
        wr(8,32'h12345678); wstrb=4'b0101; wr(8,32'haabbccdd); wstrb=15;
        rd(8,id); if(id!==32'h12bb56dd) $fatal(1,"WSTRB");
        fixed_tile=0; must_live=0; must_dead=0; upload_templates;
        trial(0,0,1,0,0,0,0,0,256,'1,0,0);
        trial(0,11,1,0,0,0,0,0,256,'1,0,11);
        trial(99,45,619837,1,0,0,0,7,11,'1,0,-1);
        trial('h1fffff9,17,7,3,1,0,0,1,256,'1,1,-1);
        trial(7,1,1,0,1,0,0,3,3,'1,0,0);  // blinker
        trial(7,1,1,1,2,0,0,3,3,'1,0,1);
        glider=(2 | (4<<5) | (7<<10));
        trial(glider,1,1,0,4,1,1,5,5,'1,0,1);
        trial(glider,1,1,3,4,-1,1,5,5,'1,0,0);
        trial(glider,1,1,36,4,1,1,5,5,'1,0,0); // leaves the tile
        trial(6 | (1<<5) | (2<<10) | (4<<10),1,1,2,3,0,0,0,256,'1,1,-1);
        must_live[16*5+5]=1; must_dead[16*6+6]=1; upload_templates;
        trial(0,33,11111,0,0,0,0,0,256,25'h1555555,0,-1);
        fixed_tile[1]=1; upload_templates;
        trial(0,9,19,3,0,0,0,0,256,'1,0,0); // edge dead at capture still disqualifies
        fixed_tile=0; must_live=0; must_dead=0; upload_templates;
        wr(8,1); wr(12,1024); wr(24,500); wr(4,1); wr(8,77); wr(4,4);
        rd(4,id); if(id!==4) $fatal(1,"abort");
        rd(8,id); if(id!==1) $fatal(1,"busy config changed");
        trial(0,5,1,0,0,0,0,0,256,'1,1,5);
        request_primitive=1;
        trial(99,1,1,3,1,0,0,4,4,'1,1,1); // 2x2 block
        trial(99,1,1,0,2,0,0,4,4,'1,0,!PRIMITIVE);
        trial(99,1,1,3,4,0,0,4,4,'1,1,!PRIMITIVE);
        trial(7,1,1,4,2,0,0,3,3,'1,1,1); // blinker
        trial(7,1,1,3,4,0,0,3,3,'1,0,!PRIMITIVE);
        trial(7,1,1,0,6,0,0,3,3,'1,1,!PRIMITIVE);
        trial(glider,1,1,2,4,1,1,5,5,'1,0,1); // translation unaffected
        $display("PASS: 512 neighborhoods, %0d jobs, %0d independent seed comparisons",runs,checks);
        $finish;
    end
    initial begin
        #10000000 $fatal(1,"timeout");
    end
endmodule
