// Enumerate the free phase-zero bits directly. Each clock advances an entire
// 4x4 board and its one-cell halo under a run-time loadable Moore rule.
module small_orbit(input clk,resetn,start,input [31:0] config_word,budget,
    input [63:0] on_mask,off_mask,input rule_we,input [3:0] rule_addr,input [31:0] rule_data,
    output reg busy,done,fault,output reg [63:0] answer,output reg [31:0] cycles,output reg [1:0] outcome);
    localparam LOAD=0,SEED=1,EVOLVE=2;
    reg [1:0] stage;
    reg [31:0] words[0:15];
    reg [8:0] load_addr;
    reg dirty,resumable,last_seed;
    reg [15:0] seed,state,common,free_cells;
    reg [35:0] exterior;
    reg [2:0] period,phase;
    reg statorless;
    wire [3:0] width=config_word[3:0],height=config_word[7:4];
    wire [15:0] shape,on_bits,off_bits;
    wire [35:0] padded,updated,outside_mask;
    wire [15:0] next_state;
    wire loading=busy && stage==LOAD && cycles!=budget;
    wire rule_bit=words[load_addr[8:5]][load_addr[4:0]];
    genvar y,x;
    generate for(y=0;y<6;y=y+1)begin: row
        for(x=0;x<6;x=x+1)begin: cell_lut
            if(x>=1 && x<=4 && y>=1 && y<=4)begin
                localparam K=(y-1)*4+x-1;
                assign padded[y*6+x]=state[K];
                assign next_state[K]=updated[y*6+x];
                assign shape[K]=x<=width && y<=height;
                assign on_bits[K]=on_mask[(y-1)*8+x-1];
                assign off_bits[K]=off_mask[(y-1)*8+x-1];
                assign outside_mask[y*6+x]=!shape[K];
            end else begin
                assign padded[y*6+x]=0;
                assign outside_mask[y*6+x]=1;
            end
            wire [8:0] neighborhood;
            for(genvar v=0;v<3;v=v+1)begin
                for(genvar u=0;u<3;u=u+1)begin
                    if(x+u>=1 && x+u<=6 && y+v>=1 && y+v<=6)
                        assign neighborhood[3*v+u]=padded[(y+v-1)*6+x+u-1];
                    else assign neighborhood[3*v+u]=0;
                end
            end
            (* ram_style="distributed" *) reg table_bit[0:511];
            always @(posedge clk) if(loading)table_bit[load_addr]<=rule_bit;
            assign updated[y*6+x]=table_bit[neighborhood];
        end
    end endgenerate
    wire [15:0] free_value=seed&free_cells;
    wire [15:0] next_free=(free_value-free_cells)&free_cells;
    wire [15:0] following=(seed&~free_cells)|next_free;
    wire escaped=|(updated&exterior);
    wire same=next_state==seed;
    wire found=seed!=0 && !escaped && same && phase==period && (!statorless || (common&next_state)==0);
    wire [63:0] packed_seed={32'b0,4'b0,seed[15:12],4'b0,seed[11:8],4'b0,seed[7:4],4'b0,seed[3:0]};
    always @(posedge clk)begin
        if(rule_we)begin words[rule_addr]<=rule_data;dirty<=1;end
        if(!resetn)begin busy<=0;done<=0;fault<=0;resumable<=0;dirty<=1;cycles<=0;end
        else if(!busy)begin
            if(start)begin
                busy<=1;done<=0;fault<=0;cycles<=0;
                if(budget==0 || (config_word[16] && !resumable))begin
                    fault<=1;busy<=0;done<=1;
                end else if(!config_word[16])begin
                    if(width<1 || width>4 || height<1 || height>4 || config_word[10:8]<1 ||
                       config_word[10:8]>4 || (config_word[11] && config_word[10:8]==1) ||
                       words[0][0] || |(on_bits&off_bits))begin
                        fault<=1;busy<=0;done<=1;resumable<=0;
                    end else begin
                        seed<=on_bits;free_cells<=shape&~(on_bits|off_bits);
                        last_seed<=0;exterior<=outside_mask;period<=config_word[10:8];
                        statorless<=config_word[11];resumable<=1;
                        stage<=dirty ? LOAD : SEED;load_addr<=0;
                    end
                end
            end
        end else if(cycles==budget)begin outcome<=2;done<=1;busy<=0;end
        else begin
            cycles<=cycles+1'b1;
            case(stage)
                LOAD:begin
                    load_addr<=load_addr+1'b1;
                    if(&load_addr)begin dirty<=0;stage<=SEED;end
                end
                SEED:if(last_seed)begin outcome<=0;done<=1;busy<=0;resumable<=0;end
                     else begin state<=seed;common<=seed;phase<=1;stage<=EVOLVE;end
                EVOLVE:if(escaped || same || phase==period || next_state==0)begin
                    seed<=following;last_seed<=next_free==0;stage<=SEED;
                    if(found)begin answer<=packed_seed;outcome<=1;done<=1;busy<=0;end
                end else begin phase<=phase+1'b1;state<=next_state;common<=common&next_state;end
            endcase
        end
    end
endmodule
