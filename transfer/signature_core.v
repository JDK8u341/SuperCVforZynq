`include "signature_ranges.vh"
module signature_core(input clk,resetn,start,input [1:0] mode,input statorless,
                      input [101:0] flips,output reg busy,done,
                      output reg [63:0] answer,output reg [31:0] cycles);
    reg [8:0] addr,left;
    reg [3:0] valid,last;
    wire issue=busy && left!=0;
    wire [3775:0] entries;
    signature_rom rom(clk,addr,entries);
    reg [15:0] weight[0:15];
    reg [17:0] groups[0:3];
    reg [19:0] sum;
    genvar i;
    generate for(i=0;i<16;i=i+1) begin: lane
        wire [235:0] word=entries[236*i+:236];
        wire compatible=!(|(word[101:0]&flips)) && !(|(word[203:102]&~flips));
        always @(posedge clk) weight[i]<=compatible ? (statorless ? word[235:220] : word[219:204]) : 0;
    end
    for(i=0;i<4;i=i+1) begin: reduction
        always @(posedge clk) groups[i]<=weight[4*i]+weight[4*i+1]+weight[4*i+2]+weight[4*i+3];
    end endgenerate
    always @(posedge clk) begin
        sum<=groups[0]+groups[1]+groups[2]+groups[3];
        valid<={valid[2:0],issue}; last<={last[2:0],issue && left==1};
        if(!resetn) begin
            busy<=0; done<=0; answer<=0; cycles<=0; addr<=0; left<=0; valid<=0; last<=0;
        end else if(start) begin
            busy<=1; done<=0; answer<=0; cycles<=0;
            case(mode)
              0: begin addr<=`SIG_BASE_0; left<=`SIG_LEN_0; end
              1: begin addr<=`SIG_BASE_1; left<=`SIG_LEN_1; end
              default: begin addr<=`SIG_BASE_2; left<=`SIG_LEN_2; end
            endcase
        end else if(busy) begin
            cycles<=cycles+1'b1;
            if(issue) begin addr<=addr+1'b1; left<=left-1'b1; end
            if(valid[3]) answer<=answer+sum;
            if(last[3]) begin done<=1; busy<=0; end
        end
    end
endmodule
