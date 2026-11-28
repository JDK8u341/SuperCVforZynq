`timescale 1ns/1ps
module diff;
    reg clk=0; always #5 clk=~clk;
    reg load,evolve,capture,summation,qualify,check_ref,early;
    reg [24:0] seed;
    reg [255:0] fixed_tile,must_live,must_dead;
    reg [1:0] dx,dy;
    reg [8:0] lo,hi;
    wire old_hit,new_hit;
    life_lane_full old(clk,load,evolve,capture,summation,qualify,seed,fixed_tile,must_live,must_dead,dx,dy,lo,hi,check_ref,early,old_hit);
    life_lane compact(clk,load,evolve,capture,summation,qualify,seed,fixed_tile,must_live,must_dead,dx,dy,lo,hi,check_ref,early,new_hit);
    integer jobs=0, generations=0, valids=0, hits=0, edge_cases=0, clipped=0;
    integer t,p,kk,x,y,i,corner,side;
    task tick(input integer l,e,c,s,q,obs);
        begin
            load=l; evolve=e; capture=c; summation=s; qualify=q; early=obs;
            @(negedge clk);
            generations=generations+1;
            if ((old.touched_edge|old.edge_now)!==compact.touched_edge) $fatal(1,"edge flags job %0d",jobs);
            if (!compact.touched_edge && old.tile!==compact.tile) $fatal(1,"tile state");
        end
    endtask
    task run_case;
        begin
            check_ref=p!=0;
            tick(1,0,0,0,0,0);
            for(kk=0;kk<t;kk=kk+1) tick(0,1,0,0,0,0);
            if(!compact.touched_edge) valids=valids+1;
            tick(0,p>0,1,0,0,0);
            if(!compact.touched_edge) begin
                if ((|(old.translated & compact.EDGE))!==compact.target_on_edge) $fatal(1,"clipped");
                if ((old.translated & ~compact.EDGE)!==compact.translated) $fatal(1,"translated");
                if(compact.target_on_edge) clipped=clipped+1;
            end
            tick(0,p>1,0,1,0,p>1 && dx==0 && dy==0);
            tick(0,p>2,0,0,1,p>2 && dx==0 && dy==0);
            for(kk=3;kk<p;kk=kk+1) tick(0,1,0,0,0,dx==0 && dy==0);
            if(new_hit!==old_hit) $fatal(1,"result at job %0d",jobs);
            hits=hits+new_hit; jobs=jobs+1; edge_cases=edge_cases+compact.touched_edge;
        end
    endtask
    initial begin
        @(negedge clk);
        for(i=0;i<2000;i=i+1) begin
            fixed_tile=0; must_live=0; must_dead=0;
            for(y=0;y<16;y=y+1) for(x=0;x<16;x=x+1) begin
                fixed_tile[16*y+x]=($urandom%16<=i%7) && (i%4==0 || (x>0 && x<15 && y>0 && y<15));
                if(i%3!=0) must_live[16*y+x]=($urandom%256==0);
                if(i%3!=1) must_dead[16*y+x]=($urandom%128==0);
            end
            dx=($urandom%3)-1; dy=($urandom%3)-1; seed=$urandom;
            t=$urandom%6; p=$urandom%8; lo=$urandom%9; hi=64+($urandom%128);
            if(i%7==0) begin t=0;p=0;lo=0;hi=256;must_live=0;must_dead=0; end
            run_case;
        end
        // Any border input must disqualify, including cells that immediately die.
        seed=0;must_live=0;must_dead=0;lo=0;hi=256;
        for(y=0;y<16;y=y+1) for(x=0;x<16;x=x+1) if(!x || x==15 || !y || y==15) begin
            fixed_tile=0; fixed_tile[16*y+x]=1; t=1; p=0; dx=0; dy=0; run_case;
            if(new_hit) $fatal(1,"initial edge");
            fixed_tile=0; must_live[16*y+x]=1; t=0; p=0; run_case;
            if(new_hit) $fatal(1,"must-live on border");
            must_live=0;
        end
        // Every possible position for a 3-in-a-row birth on each edge.
        for(side=0;side<4;side=side+1) for(i=1;i<=12;i=i+1) begin
            fixed_tile=0;
            for(kk=0;kk<3;kk=kk+1) case(side)
                0: fixed_tile[16+i+kk]=1; 1:fixed_tile[224+i+kk]=1;
                2: fixed_tile[16*(i+kk)+1]=1; 3: fixed_tile[16*(i+kk)+14]=1;
            endcase
            t=1;p=0;run_case; if(new_hit) $fatal(1,"edge birth");
        end
        // A singleton dies in one step; discarding its translated cell would
        // falsely match the empty result when the target shifts onto the ring.
        for(side=0;side<4;side=side+1) begin
            fixed_tile=0; dx=0;dy=0;
            case(side)
                0:begin fixed_tile[16+7]=1;dy=3;end 1:begin fixed_tile[224+7]=1;dy=1;end
                2:begin fixed_tile[16*7+1]=1;dx=3;end 3:begin fixed_tile[16*7+14]=1;dx=1;end
            endcase
            t=0;p=1;run_case; if(new_hit) $fatal(1,"shift to edge");
        end
        $display("PASS full/compact %0d jobs, %0d clocks, %0d valid-T, %0d end edge, %0d clipped, %0d hits",
          jobs,generations,valids,edge_cases,clipped,hits); $finish;
    end
endmodule
