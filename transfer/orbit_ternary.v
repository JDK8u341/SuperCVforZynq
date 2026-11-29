// Two generations of exact three-valued rule lookup. Each pair of adjacent
// cells shares a true dual-port RAM. A ternary row has just 27 possible codes.
module ternary_plane(input clk,load,input [14:0] write_addr,input [1:0] entry,
    input [63:0] live,unknown,output [63:0] next_live,next_unknown);
    wire [14:0] address[0:63];
    wire [1:0] value[0:63];
    genvar x,y,dy,dx,i;
    generate for(y=0;y<8;y=y+1)for(x=0;x<8;x=x+1)begin: site
        wire [4:0] row[0:2];
        for(dy=0;dy<3;dy=dy+1)begin: scan
            wire [1:0] trit[0:2];
            for(dx=0;dx<3;dx=dx+1)begin
                if(x+dx>=1 && x+dx<=8 && y+dy>=1 && y+dy<=8)begin
                    localparam K=(y+dy-1)*8+x+dx-1;
                    assign trit[dx]={unknown[K],live[K]};
                end else assign trit[dx]=0;
            end
            // Digit weights (1,3,9); map the six input bits to five LUT outputs.
            assign row[dy]=trit[0]+3*trit[1]+9*trit[2];
        end
        reg [14:0] key;
        always @(posedge clk)key<={row[2],row[1],row[0]};
        assign address[y*8+x]=key;
        assign next_live[y*8+x]=value[y*8+x][0],next_unknown[y*8+x]=value[y*8+x][1];
    end
    for(i=0;i<64;i=i+2)begin: bank
        // The highest valid key is {26,26,26}. Both ports only read while
        // searching. Programmable port A writes the same rule to all banks.
        wire [14:0] addr_a=load ? write_addr : address[i];
        wire [14:0] addr_b=address[i+1];
        for(dx=0;dx<2;dx=dx+1)begin: bit_plane
`ifdef SYNTHESIS
            // A RAMB36E1 in 32K x 1 true-dual-port mode. The unused upper
            // address pin is tied high as required for a non-cascaded block.
            wire [31:0] a,b;
            RAMB36E1 #(.RAM_MODE("TDP"),.READ_WIDTH_A(1),.READ_WIDTH_B(1),
                .WRITE_WIDTH_A(1),.WRITE_WIDTH_B(0),.DOA_REG(0),.DOB_REG(0),
                .WRITE_MODE_A("READ_FIRST"),.WRITE_MODE_B("READ_FIRST")) ram(
                .CLKARDCLK(clk),.CLKBWRCLK(clk),.ENARDEN(1'b1),.ENBWREN(1'b1),
                .ADDRARDADDR({1'b1,addr_a}),.ADDRBWRADDR({1'b1,addr_b}),
                .WEA({4{load}}),.WEBWE(8'b0),.DIADI({31'd0,entry[dx]}),.DIBDI(32'd0),
                .DIPADIP(4'd0),.DIPBDIP(4'd0),.DOADO(a),.DOBDO(b),
                .REGCEAREGCE(1'b0),.REGCEB(1'b0),.RSTRAMARSTRAM(1'b0),.RSTRAMB(1'b0),
                .RSTREGARSTREG(1'b0),.RSTREGB(1'b0),.CASCADEINA(1'b0),.CASCADEINB(1'b0),
                .INJECTDBITERR(1'b0),.INJECTSBITERR(1'b0));
            assign value[i][dx]=a[0],value[i+1][dx]=b[0];
`else
            reg entries[0:32767];
            reg a,b;
            always @(posedge clk)begin
                if(load)entries[addr_a]<=entry[dx];
                a<=entries[addr_a];b<=entries[addr_b];
            end
            assign value[i][dx]=a,value[i+1][dx]=b;
`endif
        end
    end endgenerate
endmodule

module ternary_projection(input clk,load,input [14:0] addr,input [1:0] entry,
    input [63:0] seed,unknown,shape,input period_two,statorless,output keep);
    wire [63:0] live1,x1,live2,x2;
    ternary_plane first(clk,load,addr,entry,seed&~unknown,unknown,live1,x1);
    ternary_plane second(clk,load,addr,entry,live1&shape,x1&shape,live2,x2);
    reg [63:0] s1,s2,s3,s4;
    reg reject1,first_ok,early_reject;
    reg match_phase_one;
    always @(posedge clk)begin
        s1<=seed;s2<=s1;s3<=s2;s4<=s3;
        reject1<= |(live1&~shape) || (statorless && |(s2&live1));
        match_phase_one<=((live1^s2)&shape&~(x1|unknown))==0;
        early_reject<=reject1;first_ok<=match_phase_one;
    end
    assign keep=!early_reject && (period_two ?
        (!(|(live2&~shape)) && ((live2^s4)&shape&~(x2|unknown))==0) : first_ok);
endmodule
