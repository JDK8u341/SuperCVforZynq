// Build a per-rule 4x4 witness bitmap, then find the numerically first
// nonempty initial grid satisfying each independent pair of pins.
module witness_index #(parameter FILTER=0, parameter CAM=0)(input clk,resetn,start,input [31:0] mode,count,
    input rule_we,input [3:0] rule_addr,input [31:0] rule_data,
    input query_we,input [6:0] query_addr,input [31:0] query_data,
    input [5:0] result_addr,output [31:0] result_data,
    output reg busy,done,fault,output reg [31:0] cycles);
    localparam IDLE=0,INIT=1,GO=2,WAIT_CORE=3,COMMIT=4,CHECK=5,SCAN=6,LOOKUP=7,
               FILTER_WORDS=8,PICK_WORD=9,READ_WORD=10,EMPTY=11,SET_COLUMNS=12,CAM_SCAN=13,CAM_DRAIN=14,
               FINISH_WRITE=15;
    reg [3:0] stage;
    reg [31:0] queries[0:127];
    reg [15:0] even_result[0:63],odd_result[0:63];
    always @(posedge clk) if(query_we)queries[query_addr]<=query_data;
    assign result_data={odd_result[result_addr],even_result[result_addr]};
    reg ready,resume;
    reg [11:0] built_mode;
    wire [15:0] allowed;
    genvar y,x;
    generate for(y=0;y<4;y=y+1)for(x=0;x<4;x=x+1)begin
        assign allowed[4*y+x]=x<mode[3:0] && y<mode[7:4];
    end endgenerate
    wire engine_done,engine_fault;
    wire [63:0] seed;
    wire [1:0] outcome;
    small_orbit engine(clk,resetn,stage==GO,{15'd0,resume,4'd0,mode[11:0]},32'h100000,
        64'd0,64'd0,rule_we,rule_addr,rule_data,,engine_done,engine_fault,seed,,outcome);
    wire [15:0] compact={seed[27:24],seed[19:16],seed[11:8],seed[3:0]};
    reg [9:0] word_addr;
    reg [63:0] accumulated,witness_word;
    (* ram_style="block" *) reg [63:0] presence[0:1023];
    reg [1023:0] occupied;
    reg [63:0] occupied_rows;
    reg [6:0] query;
    reg [15:0] on_bits,off_bits;
    reg [9:0] subset;
    wire [9:0] free_high=allowed[15:6]&~(on_bits[15:6]|off_bits[15:6]);
    wire [9:0] next_subset=(subset-free_high)&free_high;
    reg [5:0] selected_row;
    reg [3:0] column;
    wire [9:0] lookup_addr=FILTER ? {selected_row,column} : (on_bits[15:6]|subset);
    wire [63:0] low_accept;
    genvar k;
    generate for(k=0;k<64;k=k+1)begin
        localparam [5:0] low=k;
        assign low_accept[k]=((on_bits[5:0]&~low)==0 && (off_bits[5:0]&low)==0);
    end endgenerate
    wire [63:0] hits=witness_word&low_accept;
    // Two levels of eight-bit encoders keep the priority path short.
    function [2:0] first8(input [7:0] bits);
        casex(bits)
            8'bxxxxxxx1:first8=0; 8'bxxxxxx10:first8=1;
            8'bxxxxx100:first8=2; 8'bxxxx1000:first8=3;
            8'bxxx10000:first8=4; 8'bxx100000:first8=5;
            8'bx1000000:first8=6; default:first8=7;
        endcase
    endfunction
    wire [7:0] groups;
    generate for(k=0;k<8;k=k+1)assign groups[k]=|hits[8*k+:8]; endgenerate
    wire [2:0] group=first8(groups);
    wire [15:0] result=(|groups) ? {lookup_addr,group,first8(hits[8*group+:8])} : 0;
    wire [31:0] pins=queries[query];
    wire [63:0] eligible_rows;
    generate for(k=0;k<64;k=k+1)begin: row_filter
        localparam [5:0] rk=k;
        assign eligible_rows[k]=occupied_rows[k] && (on_bits[15:10]&~rk)==0 && (off_bits[15:10]&rk)==0;
    end endgenerate
    reg [63:0] remaining_rows;
    reg [15:0] remaining_columns;
    wire [7:0] row_groups;
    generate for(k=0;k<8;k=k+1)assign row_groups[k]=|remaining_rows[8*k+:8];endgenerate
    wire [2:0] row_group=first8(row_groups);
    wire [5:0] first_row={row_group,first8(remaining_rows[8*row_group+:8])};
    wire [15:0] eligible_columns;
    wire [5:0] column_row=CAM ? selected_row : first_row;
    wire [15:0] selected_words=occupied[16*column_row+:16];
    generate for(k=0;k<16;k=k+1)begin: column_filter
        localparam [3:0] ck=k;
        assign eligible_columns[k]=selected_words[k] && (on_bits[9:6]&~ck)==0 && (off_bits[9:6]&ck)==0;
    end endgenerate
    wire high_half=remaining_columns[7:0]==0;
    wire [3:0] first_column={high_half,first8(high_half ? remaining_columns[15:8] : remaining_columns[7:0])};
    // The orbit engine emits seeds in ascending numeric order. Up to 64
    // witnesses can be compared to a new template every cycle. Larger sets
    // fall back to the complete BRAM bitmap and occupancy directory.
    reg [6:0] num_cached;
    reg [63:0] cached_valid;
    reg [15:0] cached[0:63];
    wire valid_pins=(pins[15:0]&pins[31:16])==0 && ((pins[15:0]|pins[31:16])&~allowed)==0;
    wire [63:0] cam_matches;
    reg [63:0] match_pipe;
    reg [7:0] group_pipe;
    reg [15:0] local_winner[0:7];
    reg [6:0] tag0,tag1;
    reg valid0,valid1;
    generate if(CAM)begin
        for(k=0;k<64;k=k+1)begin
            assign cam_matches[k]=cached_valid[k] && (pins[15:0]&~cached[k])==0 &&
                                  (pins[31:16]&cached[k])==0;
        end
        for(k=0;k<8;k=k+1)begin
            always @(posedge clk)begin
                group_pipe[k]<=|match_pipe[8*k+:8];
                local_winner[k]<=cached[8*k+first8(match_pipe[8*k+:8])];
            end
        end
    end endgenerate
    wire [15:0] cam_winner=(|group_pipe) ? local_winner[first8(group_pipe)] : 0;
    wire cam_store=CAM && valid1 && (stage==CAM_SCAN || stage==CAM_DRAIN);
    wire bitmap_store=stage==EMPTY || (stage==LOOKUP && ((|groups) || (!FILTER && next_subset==0)));
    wire [6:0] write_slot=cam_store ? tag1 : query;
    wire [15:0] write_seed=cam_store ? cam_winner : stage==EMPTY ? 0 : result;
    generate if(CAM)begin: pipeline_result
        reg pending;
        reg [6:0] slot;
        reg [15:0] value;
        always @(posedge clk)begin
            pending<=resetn && (cam_store || bitmap_store);
            slot<=write_slot;value<=write_seed;
            if(pending && slot[0])odd_result[slot[6:1]]<=value;
            if(pending && !slot[0])even_result[slot[6:1]]<=value;
        end
    end else begin
        always @(posedge clk)begin
            if(bitmap_store && query[0])odd_result[query[6:1]]<=write_seed;
            if(bitmap_store && !query[0])even_result[query[6:1]]<=write_seed;
        end
    end endgenerate
    always @(posedge clk)begin
        if(CAM)begin
            match_pipe<=cam_matches;tag0<=query;tag1<=tag0;
            valid0<=resetn && stage==CAM_SCAN && valid_pins;
            valid1<=valid0;
            if(stage==INIT)begin num_cached<=0;cached_valid<=0;end
            if(stage==WAIT_CORE && engine_done && outcome==1 && !engine_fault && num_cached<65)begin
                num_cached<=num_cached+1'b1;
                if(num_cached<64)begin cached[num_cached[5:0]]<=compact;cached_valid[num_cached[5:0]]<=1;end
            end
        end
        if(stage==COMMIT)presence[word_addr]<=accumulated;
        witness_word<=occupied[lookup_addr] ? presence[lookup_addr] : 0;
        if(rule_we)ready<=0;
        if(!resetn)begin stage<=IDLE;busy<=0;done<=0;fault<=0;ready<=0;cycles<=0;end
        else begin
            if(busy)cycles<=cycles+1'b1;
            case(stage)
                IDLE: if(start)begin
                    cycles<=0;busy<=1;done<=0;fault<=0;query<=0;
                    if(mode[31:12]!=0 || mode[3:0]<1 || mode[3:0]>4 ||
                       mode[7:4]<1 || mode[7:4]>4 || mode[10:8]<1 || mode[10:8]>4 ||
                       (mode[11] && mode[10:8]==1) || count>128 ||
                       (count!=0 && (!ready || mode[11:0]!=built_mode)))begin
                        busy<=0;done<=1;fault<=1;
                    end else if(count==0)begin ready<=0;stage<=INIT;end
                    else stage<=(CAM && num_cached<=64) ? CAM_SCAN : CHECK;
                end
                INIT:begin occupied<=0;occupied_rows<=0;resume<=0;word_addr<=0;accumulated<=0;stage<=GO;end
                GO:stage<=WAIT_CORE;
                WAIT_CORE:if(engine_done)begin
                    if(engine_fault)begin busy<=0;done<=1;fault<=1;stage<=IDLE;end
                    else if(outcome==0 || (outcome==1 && compact[15:6]!=word_addr))stage<=COMMIT;
                    else begin
                        if(outcome==1)accumulated[compact[5:0]]<=1;
                        resume<=1;stage<=GO;
                    end
                end
                COMMIT:begin
                    occupied[word_addr]<=|accumulated;
                    if(|accumulated)occupied_rows[word_addr[9:4]]<=1;
                    if(outcome==0)begin
                        ready<=1;built_mode<=mode[11:0];busy<=0;done<=1;stage<=IDLE;
                    end else begin
                        word_addr<=compact[15:6];accumulated<=64'd1<<compact[5:0];
                        resume<=1;stage<=GO;
                    end
                end
                CHECK:begin
                    if(!valid_pins)begin
                        fault<=1;busy<=0;done<=1;stage<=IDLE;
                    end else begin on_bits<=pins[15:0];off_bits<=pins[31:16];subset<=0;stage<=FILTER ? FILTER_WORDS : SCAN;end
                end
                CAM_SCAN:if(!valid_pins)begin busy<=0;done<=1;fault<=1;stage<=IDLE;end
                    else if({1'b0,query}+8'd1==count)stage<=CAM_DRAIN;
                    else query<=query+1'b1;
                CAM_DRAIN:if(valid1 && tag1==query)stage<=FINISH_WRITE;
                FINISH_WRITE:begin busy<=0;done<=1;stage<=IDLE;end
                FILTER_WORDS:begin remaining_rows<=eligible_rows;stage<=PICK_WORD;end
                PICK_WORD:if(remaining_rows==0)stage<=EMPTY;
                    else begin
                        selected_row<=first_row;
                        remaining_rows<=remaining_rows&(remaining_rows-1'b1);
                        remaining_columns<=eligible_columns;
                        stage<=CAM ? SET_COLUMNS : READ_WORD;
                    end
                SET_COLUMNS:begin remaining_columns<=eligible_columns;stage<=READ_WORD;end
                READ_WORD:if(remaining_columns==0)stage<=PICK_WORD;
                    else begin column<=first_column;remaining_columns<=remaining_columns&(remaining_columns-1'b1);stage<=SCAN;end
                SCAN:stage<=LOOKUP;
                LOOKUP,EMPTY:if(stage==EMPTY || (|groups) || (!FILTER && next_subset==0))begin
                    if({1'b0,query}+8'd1==count)begin
                        if(CAM)stage<=FINISH_WRITE;
                        else begin done<=1;busy<=0;stage<=IDLE;end
                    end
                    else begin query<=query+1'b1;stage<=CHECK;end
                end else if(FILTER)stage<=READ_WORD;
                     else begin subset<=next_subset;stage<=SCAN;end
            endcase
        end
    end
endmodule
