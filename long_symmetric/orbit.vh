    // A diagonal and an unordered pair of triangles parameterize each
    // transposition orbit once. The 32 lanes jointly visit all diagonals.
    reg [9:0] upper_id, lower_id;
    wire [4:0] diagonal_id = LANE[4:0] ^ upper_id[4:0] ^ upper_id[9:5]
                            ^ lower_id[4:0] ^ lower_id[9:5];
    wire [24:0] primary_id, mirror_id;
    genvar sy,sx;
    generate for(sy=0;sy<5;sy=sy+1) begin: orbit_rows
        for(sx=0;sx<5;sx=sx+1) begin: orbit_cells
            if(sx==sy) assign primary_id[sy*5+sx]=diagonal_id[sx];
            else if(sx>sy) begin
                localparam PAIR=sy*(9-sy)/2+sx-sy-1;
                assign primary_id[sy*5+sx]=upper_id[PAIR];
            end else begin
                localparam PAIR=sx*(9-sx)/2+sy-sx-1;
                assign primary_id[sy*5+sx]=lower_id[PAIR];
            end
            assign mirror_id[sy*5+sx]=primary_id[sx*5+sy];
        end
    end endgenerate
    wire include_primary = {1'b0,primary_id}<limit;
    wire include_mirror = (upper_id!=lower_id) && ({1'b0,mirror_id}<limit);
    wire [1:0] weight = {1'b0,include_primary}+{1'b0,include_mirror};
    reg [25:0] orbit_sum;
    reg [1:0] orbit_weight;
    reg show_second;
    assign seed = (paused && (show_second || !include_primary)) ? {1'b0,mirror_id} : {1'b0,primary_id};
    task advance_seed;
        begin
            if(lower_id==upper_id) begin
                lower_id<=0;
                upper_id<=upper_id+1'b1;
                if(upper_id==LAST_TRIANGLE) done<=1;
            end else lower_id<=lower_id+1'b1;
            state<=LOAD;
        end
    endtask
