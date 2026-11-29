// Exact vacuum-boundary search. Each step appends all locally legal temporal
// symbols in parallel, taking one and saving the remaining siblings in BRAM.
module frontier_core(input clk,resetn,start,input [31:0] config_word,budget,
    input [63:0] pinned_on,pinned_off,input rule_we,input [3:0] rule_addr,
    input [31:0] rule_data,output reg busy,done,fault,output reg [63:0] answer,
    output reg [31:0] cycles,output reg [1:0] outcome,input yield_req);
    localparam EXPLORE=0,POP=1,RESTORE=2,RETRY=3;
    localparam EXHAUSTED=0,MATCH=1,SLICE=2;
    reg [1:0] mode;
    reg [3:0] width,height,x,y;
    reg [2:0] period;
    reg [3:0] prefix_len;
    reg [11:0] prefix_bits;
    reg statorless,nonempty,changed1,changed2,resumable;
    reg [87:0] history;
    reg [63:0] seed;
    reg [15:0] siblings;
    reg [6:0] sp;
    reg [31:0] rules[0:15];
    always @(posedge clk) if(rule_we) rules[rule_addr]<=rule_data;
    wire [3:0] mask=(period==4 ? 4'b1111 : period==3 ? 4'b0111 : period==2 ? 4'b0011 : 4'b0001);
    wire inside_box=x<width && y<height;
    wire [5:0] cell_index={y[2:0],x[2:0]};
    wire [3:0] accepts_zero,accepts_one;
    wire [3:0] centers={history[76],history[54],history[32],history[10]};
    wire [3:0] targets=(centers>>1) | ((centers[0] ? (mask^(mask>>1)) : 4'b0));
    genvar p;
    generate for(p=0;p<4;p=p+1) begin: phase
        wire [21:0] h=history[p*22 +: 22];
        wire [7:0] key={h[0],h[1],h[9],h[10],h[11],h[19],h[20],h[21]};
        wire [31:0] low=rules[{1'b0,key[7:5]}],high=rules[{1'b1,key[7:5]}];
        assign accepts_zero[p]=(low[key[4:0]]==targets[p]);
        assign accepts_one[p]=(high[key[4:0]]==targets[p]);
    end endgenerate
    wire [15:0] legal;
    genvar s;
    generate for(s=0;s<16;s=s+1) begin: candidate
        localparam [3:0] symbol=s;
        wire shape_ok=inside_box ? (symbol[0] ? !pinned_off[cell_index] : !pinned_on[cell_index]) : symbol==0;
        // Replicated engines split the first three phase-zero cell histories.
        wire prefix_ok=y!=0 || x>=prefix_len || symbol==prefix_bits[(x[1:0]*4) +: 4];
        assign legal[s]=!(|(symbol&~mask)) && shape_ok && prefix_ok && (!statorless || symbol!=mask) &&
            (((accepts_zero&~symbol)|(accepts_one&symbol))&mask)==mask;
    end endgenerate
    wire [15:0] choices=mode==RETRY ? siblings : legal;
    wire [15:0] rest=choices&(choices-1'b1);
    wire [15:0] first=choices^rest;
    wire [3:0] selected={|(first&16'hff00),|(first&16'hf0f0),|(first&16'hcccc),|(first&16'haaaa)};
    wire take=busy && (mode==EXPLORE || mode==RETRY) && choices!=0 && cycles!=budget && !yield_req;
    wire [87:0] following;
    generate for(p=0;p<4;p=p+1) begin: shift
        assign following[p*22 +: 22]={history[p*22 +: 21],selected[p]};
    end endgenerate
    // Only genuine branch points occupy stack entries (maximum 64 cells).
    (* ram_style="block" *) reg [114:0] stack[0:63];
    reg [114:0] frame;
    always @(posedge clk) begin
        if(take && rest!=0)
            stack[sp[5:0]]<={history,x,y,nonempty,changed1,changed2,rest};
        frame<=stack[sp[5:0]-1'b1];
    end
    always @(posedge clk) begin
        if(!resetn) begin busy<=0;done<=0;fault<=0;resumable<=0;cycles<=0;outcome<=0;answer<=0;end
        else if(!busy) begin
            if(start) begin
                busy<=1;done<=0;fault<=0;cycles<=0;answer<=0;
                if(config_word[16]) begin
                    if(!resumable || budget==0) begin busy<=0;done<=1;fault<=1;end
                end else begin
                    width<=config_word[3:0];height<=config_word[7:4];period<=config_word[10:8];
                    prefix_len<={1'b0,config_word[14:12]};prefix_bits<=config_word[31:20];
                    statorless<=config_word[11];history<=0;seed<=0;x<=0;y<=0;sp<=0;
                    nonempty<=0;changed1<=0;changed2<=0;mode<=EXPLORE;resumable<=1;
                    if(config_word[3:0]<1 || config_word[3:0]>8 || config_word[7:4]<1 ||
                       config_word[7:4]>8 || config_word[10:8]<1 || config_word[10:8]>4 ||
                       (config_word[11] && config_word[10:8]==1) || budget==0 ||
                       rules[0][0] || |(pinned_on&pinned_off)) begin
                        busy<=0;done<=1;fault<=1;resumable<=0;
                    end
                end
            end
        end else if((cycles==budget || yield_req) && (mode==EXPLORE || mode==RETRY)) begin
            busy<=0;done<=1;outcome<=SLICE;
        end else begin
            // POP and RESTORE form a fixed two-cycle BRAM read. Stop at the next
            // stable node if the budget expires during that read.
            if(cycles!=budget) cycles<=cycles+1'b1;
            case(mode)
                EXPLORE,RETRY: if(choices==0) mode<=POP;
                    else begin
                        if(rest!=0) sp<=sp+1'b1;
                        if(inside_box) seed[cell_index]<=selected[0];
                        history<=following;
                        nonempty<=nonempty|selected[0];
                        changed1<=changed1|((selected!=0) && (selected!=mask));
                        changed2<=changed2|(selected[0]^selected[2])|(selected[1]^selected[3]);
                        if(x==9) begin x<=0;y<=y+1'b1;end
                        else x<=x+1'b1;
                        if(x==9 && y==height+1'b1) begin
                            mode<=POP;
                            if(nonempty && (period==1 || (period==4 ? changed2 : changed1))) begin
                                answer<=seed;outcome<=MATCH;busy<=0;done<=1;
                            end
                        end else mode<=EXPLORE;
                    end
                POP: if(sp==0) begin busy<=0;done<=1;resumable<=0;outcome<=EXHAUSTED;end
                     else mode<=RESTORE;
                RESTORE: begin
                    {history,x,y,nonempty,changed1,changed2,siblings}<=frame;
                    sp<=sp-1'b1;mode<=RETRY;
                end
            endcase
        end
    end
endmodule
