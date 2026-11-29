// Exhaustive stationary P1/P2 search. Project the recurrence onto each half
// of the free cells, then test only the Cartesian product of the two lists.
module orbit_split #(parameter TERNARY=0, parameter LANES=1)(input clk,resetn,start,input [31:0] mode,
    input [63:0] on_bits,off_bits,partition,input rule_we,input [3:0] rule_addr,
    input [31:0] rule_data,input table_we,page_we,input [9:0] table_word,
    output reg busy,done,fault,output reg [63:0] minimum,
    output reg [31:0] total,cycles,output reg [10:0] count_a,count_b,
    output capture,output [63:0] captured_seed);
    localparam IDLE=0, LOAD=1, SET_A=2, SET_B=3, ENUMERATE=4,
               WAIT_HALF=5, SET_PRODUCT=6, PRODUCT=7, WAIT_PRODUCT=8, FAULT_DRAIN=9, REDUCE=10;
    reg [3:0] stage;
    reg dirty,writing_b,whole;
    reg [15:0] load_pos;
    wire load_done=TERNARY ? load_pos==16'd32768 : load_pos==16'd512;
    reg [31:0] rules[0:15];
    reg write_lut,lut_bit;
    reg [8:0] lut_addr;
    always @(posedge clk)begin
        write_lut<=resetn && stage==LOAD && load_pos<512;
        lut_bit<=rules[load_pos[8:5]][load_pos[4:0]];
        lut_addr<=load_pos[8:0];
    end
    wire [63:0] box;
    genvar y,x;
    generate for(y=0;y<8;y=y+1)for(x=0;x<8;x=x+1)
        assign box[8*y+x]=x<mode[3:0] && y<mode[7:4];
    endgenerate
    wire [63:0] free_bits=box&~(on_bits|off_bits);
    reg [63:0] shape,pins,mask_a,mask_b,group_mask,subset,known1,known2;
    reg period_two,statorless;
    function [63:0] dilate;
        input [63:0] bits;
        reg [63:0] row;
        begin
            row=bits|((bits&64'h7f7f7f7f7f7f7f7f)<<1)|((bits&64'hfefefefefefefefe)>>1);
            dilate=row|(row<<8)|(row>>8);
        end
    endfunction
    wire [63:0] unknown=(stage==SET_A) ? mask_b : mask_a;
    wire [63:0] uncertain1=dilate(unknown)&shape;
    wire [63:0] following;
    wire [8:0] carry;
    assign carry[0]=1;
    generate for(y=0;y<8;y=y+1)begin: enumerate_row
        wire [7:0] mask=group_mask[y*8+:8], value=subset[y*8+:8];
        assign carry[y+1]=carry[y] && value==mask;
        assign following[y*8+:8]=carry[y] ? ((value-mask)&mask) : value;
    end endgenerate
    (* ram_style="block" *) reg [63:0] list_a[0:1023];
    reg [9:0] index_a,index_b,issued;
    wire end_b={1'b0,index_b}+LANES>=count_b;
    wire end_pair=end_b && {1'b0,index_a}+11'd1==count_a;
    reg [63:0] read_a,partial,seed0;
    wire [63:0] read_b[0:LANES-1];
    reg [7:0] valid,last;
    always @(posedge clk)begin
        read_a<=list_a[index_a];
        partial<=pins|subset;
        seed0<=whole ? read_a|read_b[0] : partial;
        if(!resetn)begin valid<=0;last<=0;end
        else begin
            valid<={valid[6:0],stage==ENUMERATE || stage==PRODUCT};
            last<={last[6:0],(stage==ENUMERATE && (carry[8] || &issued)) || (stage==PRODUCT && end_pair)};
        end
    end
    wire [63:0] next1,next2;
    wire escape1,escape2;
    reg [63:0] state1,seed1,seed2,first2,state2,seed3,seed4,seed5;
    reg outside1,outside2,pass1,pass2,pass3;
    orbit_plane first(clk,write_lut,lut_addr,lut_bit,seed0,shape,next1,escape1);
    orbit_plane second(clk,write_lut,lut_addr,lut_bit,state1,shape,next2,escape2);
    // Under the bounded-orbit hypothesis the exterior is known dead at every
    // generation. For projections, an unknown dependency disables comparison.
    always @(posedge clk)begin
        state1<=next1&shape;seed1<=seed0;outside1<=escape1;
        state2<=next2;first2<=state1;seed2<=seed1;
        outside2<=outside1 || (period_two && escape2);
        seed3<=seed2;
        pass1<=period_two ? (((state2^seed2)&known2)==0) : (((first2^seed2)&known1)==0);
        pass2<=(!statorless || (first2&seed2&known1)==0) &&
               (!whole || (!outside2 && seed2!=0 && (!period_two || first2!=seed2)));
        seed4<=seed3;pass3<=pass1 && pass2;
        seed5<=seed4;
    end
    reg accepted;
    always @(posedge clk)accepted<=pass3;
    wire partial_ok;
    generate if(TERNARY)begin: three_values
        // The host streams compact base-3-order entries into a staging RAM.
        // Expand the physical row address as 27 rows padded to a stride of 32.
        (* ram_style="block" *) reg [31:0] packed_rules[0:1230];
        reg [10:0] word_ptr;
        reg [1:0] table_page;
        reg [3:0] nibble,slot_q;
        reg [31:0] data_q;
        reg [14:0] key_q,key_qq;
        reg enable_q,enable_qq;
        reg [1:0] trit_q;
        wire legal=load_pos[4:0]<27 && load_pos[9:5]<27 && load_pos[14:10]<27;
        always @(posedge clk)begin
            // AXI words 512..1023 form a window into the current write page.
            if(table_we)packed_rules[{table_page,table_word[8:0]}]<=rule_data;
            data_q<=packed_rules[word_ptr];
            slot_q<=nibble;key_q<=load_pos[14:0];
            enable_q<=resetn && stage==LOAD && !load_pos[15] && legal;
            key_qq<=key_q;trit_q<=data_q[slot_q*2+:2];enable_qq<=enable_q;
            if(stage!=LOAD)begin word_ptr<=0;nibble<=0;end
            else if(legal && !load_pos[15])begin
                nibble<=nibble+1'b1;
                if(&nibble)word_ptr<=word_ptr+1'b1;
            end
        end
        always @(posedge clk)if(page_we)table_page<=rule_data[1:0];
        reg [63:0] other;
        always @(posedge clk)if(stage==SET_A || stage==SET_B)other<=unknown;
        wire keep;
        reg keep_q;
        ternary_projection project(clk,enable_qq,key_qq,trit_q,seed0,other,shape,period_two,statorless,keep);
        always @(posedge clk)keep_q<=keep;
        assign partial_ok=keep_q;
    end else assign partial_ok=accepted;
    endgenerate
    // At edge i+6, seed5/accepted and valid[6] describe the same issue.
    wire hit=valid[6] && (whole ? accepted : partial_ok);
    // Complete witness stream for single-product-lane builds.
    assign capture=whole && busy && hit,captured_seed=seed5;
    always @(posedge clk)begin
        if(hit && !whole && !writing_b)list_a[count_a[9:0]]<=seed5;
    end
    genvar lane;
    wire [31:0] lane_count[0:LANES-1];
    wire [63:0] lane_min[0:LANES-1];
    assign lane_count[0]=0,lane_min[0]=0;
    generate for(lane=0;lane<LANES;lane=lane+1)begin: parallel_product
        (* ram_style="block" *) reg [63:0] bank[0:1024/LANES-1];
        reg [63:0] read_bank;
        always @(posedge clk)begin
            if(hit && !whole && writing_b && (count_b%LANES)==lane)
                bank[count_b[9:0]/LANES]<=seed5;
            read_bank<=bank[index_b/LANES];
        end
        assign read_b[lane]=read_bank;
        if(lane!=0)begin
            wire active=stage==PRODUCT && {1'b0,index_b}+lane<count_b;
            orbit_product_lane check(clk,resetn,start,active,read_a,read_bank,shape,period_two,statorless,
                write_lut,lut_addr,lut_bit,lane_count[lane],lane_min[lane]);
        end
    end endgenerate
    reg [1:0] reducing;
    always @(posedge clk)begin
        if(rule_we)begin rules[rule_addr]<=rule_data;dirty<=1;end
        if(!resetn)begin stage<=IDLE;busy<=0;done<=0;fault<=0;dirty<=1;cycles<=0;end
        else begin
            if(busy)cycles<=cycles+1'b1;
            if(hit && busy)begin
                if(whole)begin
                    total<=total+1'b1;
                    if(total==0 || seed5<minimum)minimum<=seed5;
                end else if(writing_b)count_b<=count_b+1'b1;
                else count_a<=count_a+1'b1;
            end
            case(stage)
                IDLE:if(start)begin
                    done<=0;fault<=0;cycles<=0;total<=0;minimum<=0;count_a<=0;count_b<=0;
                    pins<=on_bits;shape<=box;mask_a<=partition;mask_b<=free_bits&~partition;
                    period_two<=mode[10:8]==2;statorless<=mode[11];whole<=0;
                    if(mode[3:0]<1 || mode[3:0]>8 || mode[7:4]<1 || mode[7:4]>8 ||
                       (mode[10:8]!=1 && mode[10:8]!=2) || mode[31:12]!=0 ||
                       (mode[11] && mode[10:8]!=2) || rules[0][0] ||
                       |(partition&~free_bits) || |(on_bits&off_bits) || |((on_bits|off_bits)&~box))begin
                        done<=1;fault<=1;
                    end else begin busy<=1;load_pos<=0;stage<=dirty ? LOAD : SET_A;end
                end
                LOAD:begin
                    load_pos<=load_pos+1'b1;
                    if(load_done)begin dirty<=0;stage<=SET_A;end
                end
                SET_A,SET_B:begin
                    writing_b<=stage==SET_B;subset<=0;issued<=0;
                    group_mask<=stage==SET_A ? mask_a : mask_b;
                    known1<=shape&~uncertain1;known2<=shape&~dilate(uncertain1);
                    stage<=ENUMERATE;
                end
                ENUMERATE:begin
                    subset<=following;issued<=issued+1'b1;
                    if(carry[8])stage<=WAIT_HALF;
                    else if(&issued)begin stage<=FAULT_DRAIN;fault<=1;end
                end
                WAIT_HALF:if(last[6])stage<=writing_b ? SET_PRODUCT : SET_B;
                SET_PRODUCT:begin
                    if(count_a==0 || count_b==0)begin stage<=IDLE;done<=1;busy<=0;end
                    else begin
                        whole<=1;known1<=shape;known2<=shape;
                        index_a<=0;index_b<=0;stage<=PRODUCT;
                    end
                end
                PRODUCT:begin
                    if(end_b)begin index_b<=0;index_a<=index_a+1'b1;end
                    else index_b<=index_b+LANES;
                    if(end_pair)stage<=WAIT_PRODUCT;
                end
                WAIT_PRODUCT:if(last[6])begin
                    if(LANES==1)begin stage<=IDLE;done<=1;busy<=0;end
                    else begin reducing<=1;stage<=REDUCE;end
                end
                REDUCE:begin
                    total<=total+lane_count[reducing];
                    if(lane_count[reducing]!=0 && (total==0 || lane_min[reducing]<minimum))minimum<=lane_min[reducing];
                    reducing<=reducing+1'b1;
                    if(reducing==LANES-1)begin stage<=IDLE;done<=1;busy<=0;end
                end
                FAULT_DRAIN:if(last[6])begin stage<=IDLE;done<=1;busy<=0;end
            endcase
        end
    end
endmodule

// A complete seed from a striped B bank. Accumulate per lane so the product
// can issue every clock without a wide cross-lane minimum on the feedback path.
module orbit_product_lane(input clk,resetn,start,issue,input [63:0] a,b,shape,
    input period_two,statorless,load,input [8:0] addr,input lut_bit,
    output reg [31:0] count,output reg [63:0] minimum);
    reg [63:0] seed,s1,s2,s3,state1,state2;
    reg outside1,first_ok;
    wire [63:0] n1,n2;
    wire e1,e2;
    orbit_plane first(clk,load,addr,lut_bit,seed,shape,n1,e1);
    orbit_plane second(clk,load,addr,lut_bit,state1,shape,n2,e2);
    reg [4:0] valid;
    reg accept;
    always @(posedge clk)begin
        if(!resetn)valid<=0;else valid<={valid[3:0],issue};
        seed<=a|b;s1<=seed;s2<=s1;s3<=s2;
        state1<=n1;outside1<=e1;state2<=n2;
        first_ok<=!outside1 && s1!=0 && (period_two ?
                  (!e2 && state1!=s1 && (!statorless || (state1&s1)==0)) : state1==s1);
        accept<=first_ok && (!period_two || state2==s2);
        if(start)begin count<=0;minimum<=0;end
        else if(valid[4] && accept)begin
            count<=count+1'b1;
            if(count==0 || s3<minimum)minimum<=s3;
        end
    end
endmodule
