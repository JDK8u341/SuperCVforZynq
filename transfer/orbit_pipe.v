// One initial assignment per clock. The rule is broadcast to distributed RAMs
// replicated at every cell of every time stage. The 10x10 update includes the
// one-cell halo of the 8x8 register; this is sufficient for a non-B0 rule.
module orbit_plane(input clk,load,input [8:0] lut_addr,input lut_bit,
                   input [63:0] state,shape,output [63:0] next_state,output escape);
    wire [99:0] padded,updated,exterior;
    genvar y,x,v,u;
    generate for(y=0;y<10;y=y+1)for(x=0;x<10;x=x+1)begin: cell_grid
        if(x>0 && x<9 && y>0 && y<9)begin
            localparam K=(y-1)*8+x-1;
            assign padded[y*10+x]=state[K],next_state[K]=updated[y*10+x],exterior[y*10+x]=!shape[K];
        end else assign padded[y*10+x]=0,exterior[y*10+x]=1;
        wire [8:0] neighborhood;
        for(v=0;v<3;v=v+1)for(u=0;u<3;u=u+1)begin
            if(y+v>0 && y+v<11 && x+u>0 && x+u<11)
                assign neighborhood[3*v+u]=padded[(y+v-1)*10+x+u-1];
            else assign neighborhood[3*v+u]=0;
        end
        (* ram_style="distributed" *) reg rule_memory[0:511];
        always @(posedge clk)if(load)rule_memory[lut_addr]<=lut_bit;
        assign updated[10*y+x]=rule_memory[neighborhood];
    end endgenerate
    assign escape=|(updated&exterior);
endmodule

module orbit_pipe(input clk,resetn,start,input [31:0] config_word,budget,
    input [63:0] on_bits,off_bits,input rule_we,input [3:0] rule_addr,input [31:0] rule_data,
    output reg busy,done,fault,output reg [63:0] minimum,total,output reg [31:0] cycles,
    output reg [1:0] outcome,output capture,output [63:0] captured_seed);
    localparam DEPTH=6, IDLE=0, LOAD=1, ISSUE=2, DRAIN=3;
    reg [1:0] stage;
    reg dirty,resumable,exhausted;
    reg [31:0] rules[0:15],remaining;
    reg [8:0] load_addr,lut_addr_q;
    reg lut_bit_q,load_q;
    reg [63:0] seed,free_cells,shape;
    reg [2:0] period;
    reg [1:0] dx,dy;
    reg statorless;
    wire [63:0] box;
    wire [8:0] carry;
    assign carry[0]=1;
    wire [63:0] following;
    genvar y,x,j;
    generate for(y=0;y<8;y=y+1)begin: seed_row
        for(x=0;x<8;x=x+1)assign box[8*y+x]=x<config_word[3:0] && y<config_word[7:4];
        wire [7:0] f=free_cells[8*y+:8],s=seed[8*y+:8];
        assign carry[y+1]=carry[y] && (s&f)==f;
        assign following[8*y+:8]=carry[y] ? (s&~f)|(((s&f)-f)&f) : s;
    end endgenerate
    wire [63:0] horizontal=dx==1 ? (seed&64'h7f7f7f7f7f7f7f7f)<<1 :
                           dx==2 ? (seed&64'hfefefefefefefefe)>>1 : seed;
    wire [63:0] target=dy==1 ? horizontal<<8 : dy==2 ? horizontal>>8 : horizontal;
    wire losses=(dx==1 && |(seed&64'h8080808080808080)) || (dx==2 && |(seed&64'h0101010101010101)) ||
                (dy==1 && |seed[63:56]) || (dy==2 && |seed[7:0]) || |(target&~shape);
    // Pipeline the rule mux separately from the long distributed-RAM write bus.
    // The last write must reach every copy before the first candidate issues.
    reg load_tail;
    always @(posedge clk)begin
        load_q<=resetn && stage==LOAD && !load_tail;
        lut_addr_q<=load_addr;
        lut_bit_q<=rules[load_addr[8:5]][load_addr[4:0]];
    end
    // Register rule outputs before reduction and phase checks. Each plane has
    // a separate comparison stage so that rule lookup and wide reductions
    // never share a combinational path across generations.
    wire [63:0] states[0:DEPTH],original[0:DEPTH],targets[0:DEPTH],common[0:DEPTH];
    wire [DEPTH:0] viable,valid,last;
    assign states[0]=seed,original[0]=seed,targets[0]=target,common[0]=seed;
    assign viable[0]=seed!=0 && !losses,valid[0]=stage==ISSUE;
    assign last[0]=stage==ISSUE && (carry[8] || remaining==1);
    generate for(j=0;j<DEPTH;j=j+1)begin: generation
        wire [63:0] update;
        wire escapes;
        orbit_plane plane(clk,load_q,lut_addr_q,lut_bit_q,states[j],shape,update,escapes);
        reg [63:0] n0,o0,t0,c0,n1,o1,t1,c1;
        reg outside,v0,v1,l0,l1,ok0,ok1;
        wire [63:0] next_common=c0&n0;
        wire phase_ok=!outside && n0!=0 &&
            (j+1==period ? n0==t0 && (!statorless || next_common==0) :
                           (dx!=0 || dy!=0 || n0!=o0));
        always @(posedge clk)begin
            n0<=update;outside<=escapes;o0<=original[j];t0<=targets[j];c0<=common[j];ok0<=viable[j];
            n1<=n0;o1<=o0;t1<=t0;c1<=next_common;
            ok1<=ok0 && (j+1>period || phase_ok);
            if(!resetn)begin v0<=0;v1<=0;l0<=0;l1<=0;end
            else begin v0<=valid[j];v1<=v0;l0<=last[j];l1<=l0;end
        end
        assign states[j+1]=n1,original[j+1]=o1,targets[j+1]=t1,common[j+1]=c1;
        assign viable[j+1]=ok1,valid[j+1]=v1,last[j+1]=l1;
    end endgenerate
    assign capture=valid[DEPTH] && viable[DEPTH],captured_seed=original[DEPTH];
    always @(posedge clk)begin
        if(rule_we)begin rules[rule_addr]<=rule_data;dirty<=1;resumable<=0;end
        if(!resetn)begin stage<=IDLE;dirty<=1;resumable<=0;busy<=0;done<=0;fault<=0;cycles<=0;end
        else begin
            if(busy)cycles<=cycles+1'b1;
            if(valid[DEPTH] && viable[DEPTH])begin
                total<=total+1'b1;
                if(total==0)minimum<=original[DEPTH];
            end
            case(stage)
                IDLE:if(start)begin
                    done<=0;fault<=0;busy<=1;cycles<=0;remaining<=budget;
                    if(budget==0 || (config_word[16] && !resumable))begin fault<=1;done<=1;busy<=0;end
                    else if(config_word[16])stage<=ISSUE;
                    else begin
                        shape<=box;free_cells<=box&~(on_bits|off_bits);seed<=on_bits;total<=0;minimum<=0;
                        period<=config_word[10:8];statorless<=config_word[11];dx<=config_word[13:12];dy<=config_word[15:14];
                        resumable<=0;load_addr<=0;load_tail<=0;
                        if(config_word[3:0]<1 || config_word[3:0]>8 || config_word[7:4]<1 || config_word[7:4]>8 ||
                           config_word[10:8]<1 || config_word[10:8]>DEPTH || config_word[13:12]==3 || config_word[15:14]==3 ||
                           (config_word[11] && (config_word[15:12]!=0 || config_word[10:8]==1)) ||
                           rules[0][0] || |(on_bits&off_bits) || |((on_bits|off_bits)&~box))begin
                            fault<=1;busy<=0;done<=1;
                        end else begin resumable<=1;stage<=dirty ? LOAD : ISSUE;end
                    end
                end
                LOAD:begin
                    load_addr<=load_addr+1'b1;
                    if(&load_addr)load_tail<=1;
                    if(load_tail)begin dirty<=0;stage<=ISSUE;end
                end
                ISSUE:begin
                    seed<=following;remaining<=remaining-1'b1;
                    if(last[0])begin exhausted<=carry[8];stage<=DRAIN;end
                end
                DRAIN:if(last[DEPTH])begin
                    busy<=0;done<=1;outcome<=exhausted ? 0 : 2;resumable<=!exhausted;stage<=IDLE;
                end
            endcase
        end
    end
endmodule
