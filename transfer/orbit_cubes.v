// A cube stores its fixed-live cells and its independently variable cells.
// Each lane intersects one disjoint cube with the incoming pins per cycle.
module orbit_cube_lane #(parameter REGISTER_WRITES=0)(input clk,start,write_en,input [10:0] address,
    input [127:0] upload,input issue,input [63:0] pins_on,pins_off,
    output reg [63:0] count,minimum);
    (* ram_style="block" *) reg [127:0] cubes[0:2047];
    reg [127:0] memory_data;
    wire [127:0] entry;
    wire read_valid;
    always @(posedge clk)memory_data<=cubes[address];
    generate if(REGISTER_WRITES)begin: write_port
        reg enable;
        reg [10:0] dest;
        (* max_fanout=32 *) reg [127:0] payload;
        if(REGISTER_WRITES==2)begin: read_port
            reg [127:0] read_data;
            reg issue_q;
            assign entry=read_data,read_valid=issue_q;
            always @(posedge clk)begin
                // This maps to the BRAM output register, taking the memory
                // access out of the pin reduction.
                read_data<=memory_data;
                issue_q<=!start && issue;
            end
        end else begin
            assign entry=memory_data,read_valid=issue;
        end
        always @(posedge clk)begin
            enable<=write_en;
            dest<=address;
            payload<=upload;
            if(enable)cubes[dest]<=payload;
        end
    end else begin
        assign entry=memory_data,read_valid=issue;
        always @(posedge clk)if(write_en)cubes[address]<=upload;
    end endgenerate
    wire [63:0] fixed_cells=entry[63:0],wild=entry[127:64];
    wire [63:0] available=wild&~(pins_on|pins_off);
    reg [5:0] valid_pipe,subtract_pipe;
    reg [63:0] fixed0,wild0,min1,min2,min3,min4,min5;
    reg [7:0] occupied_row;
    reg [63:0] candidates;
    reg [2:0] n4[0:15];
    reg [3:0] n8[0:7];
    reg [4:0] n16[0:3];
    reg [5:0] n32[0:1];
    reg [6:0] n64;
    genvar k;
    generate for(k=0;k<16;k=k+1)begin
        wire [3:0] v=available[4*k+:4];
        always @(posedge clk)n4[k]<=v[0]+v[1]+v[2]+v[3];
    end
    for(k=0;k<8;k=k+1)begin
        wire [7:0] row=available[8*k+:8];
        always @(posedge clk)begin
            n8[k]<=n4[2*k]+n4[2*k+1];
            occupied_row[k]<=|row;
            wild0[8*k+:8]<=row&(~row+8'd1);
            fixed0[8*k+:8]<=fixed_cells[8*k+:8]|pins_on[8*k+:8];
        end
        if(k==0)always @(posedge clk)
            min1[7:0]<=subtract_pipe[0] ? wild0[7:0] : fixed0[7:0];
        else always @(posedge clk)
            min1[8*k+:8]<=subtract_pipe[0] ? ((|occupied_row[k-1:0]) ? 0 : wild0[8*k+:8]) : fixed0[8*k+:8];
    end
    for(k=0;k<4;k=k+1)always @(posedge clk)n16[k]<=n8[2*k]+n8[2*k+1];
    for(k=0;k<2;k=k+1)always @(posedge clk)n32[k]<=n16[2*k]+n16[2*k+1];
    endgenerate
    reg issued;
    always @(posedge clk)begin
        issued<=read_valid;
        valid_pipe<={valid_pipe[4:0],issued && !(|(pins_on&~(fixed_cells|wild))) &&
            !(|(pins_off&fixed_cells)) && (|(fixed_cells|pins_on|available))};
        subtract_pipe<={subtract_pipe[4:0],!(|(fixed_cells|pins_on))};
        min2<=min1;min3<=min2;min4<=min3;min5<=min4;
        n64<=n32[0]+n32[1];
        candidates<=64'd1<<n64;
        if(start)begin count<=0;minimum<=0;valid_pipe<=0;issued<=0;end
        else if(valid_pipe[5])begin
            count<=count+candidates-subtract_pipe[5];
            if(minimum==0 || min5<minimum)minimum<=min5;
        end
    end
endmodule

module orbit_cubes #(parameter REGISTER_WRITES=0)(input clk,resetn,start,input [31:0] first_cube,length,
    input [63:0] pins_on,pins_off,input upload_we,input [2:0] upload_word,input [31:0] data,
    input capture,input [13:0] capture_index,input [63:0] capture_seed,
    output reg busy,done,fault,output reg [63:0] minimum,total,output reg [31:0] cycles);
    localparam IDLE=0,SCAN=1,DRAIN=2,REDUCE=3;
    reg [1:0] state;
    reg [127:0] staging;
    reg [10:0] group_index;
    reg [14:0] left;
    reg [3:0] delay_count;
    reg [2:0] lane_index;
    wire commit=capture || (upload_we && upload_word==4);
    wire [13:0] write_index=capture ? capture_index : data[13:0];
    wire [10:0] address=commit ? write_index[13:3] : group_index;
    wire [127:0] payload=capture ? {64'b0,capture_seed} : staging;
    wire [63:0] counts[0:7],mins[0:7];
    genvar i;
    generate for(i=0;i<8;i=i+1)begin: lanes
        orbit_cube_lane #(.REGISTER_WRITES(REGISTER_WRITES)) lane(clk,start,commit && write_index[2:0]==i,address,payload,
            state==SCAN && left>i,pins_on,pins_off,counts[i],mins[i]);
    end endgenerate
    always @(posedge clk)begin
        if(upload_we && upload_word<4)staging[32*upload_word+:32]<=data;
        if(!resetn)begin state<=IDLE;busy<=0;done<=0;fault<=0;cycles<=0;end
        else begin
            if(busy)cycles<=cycles+1'b1;
            case(state)
                IDLE:if(start)begin
                    done<=0;fault<=0;total<=0;minimum<=0;cycles<=0;
                    group_index<=first_cube[13:3];left<=length[14:0];lane_index<=0;
                    if(first_cube[2:0]!=0 || first_cube>16384 || length>16384 ||
                       first_cube[14:0]+{1'b0,length[14:0]}>16'd16384 || (|(pins_on&pins_off)))begin
                        done<=1;fault<=1;
                    end else if(length==0)done<=1;
                    else begin busy<=1;state<=SCAN;end
                end
                SCAN:if(left<=8)begin delay_count<=REGISTER_WRITES==2 ? 9 : 8;state<=DRAIN;end
                     else begin group_index<=group_index+1'b1;left<=left-8;end
                DRAIN:if(delay_count==0)state<=REDUCE;
                      else delay_count<=delay_count-1'b1;
                REDUCE:begin
                    total<=total+counts[lane_index];
                    if(mins[lane_index]!=0 && (minimum==0 || mins[lane_index]<minimum))
                        minimum<=mins[lane_index];
                    if(&lane_index)begin done<=1;busy<=0;state<=IDLE;end
                    lane_index<=lane_index+1'b1;
                end
            endcase
        end
    end
endmodule
