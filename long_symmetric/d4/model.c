/* Independent T256 cycle and guard model. Include the generated class_table.h. */
#define LIFE_SCALAR 1
#include "../../cpu/life_cpu.c"
#include "class_table.h"
#include <stdio.h>
#include <inttypes.h>
#include <stdlib.h>

static unsigned free_lut[1u<<17],ring_lut[256];
static unsigned scatter(unsigned v,const unsigned char *map,unsigned n) {
    unsigned out=0;
    for(unsigned i=0;i<n;++i)out|=((v>>i)&1u)<<map[i];
    return out;
}
static unsigned transform(unsigned s,int g) {
    unsigned out=0;
    for(int i=0;i<25;++i) {
        int x=i%5,y=i/5;
        if(g&1)x=4-x;
        if(g&2)y=4-y;
        out|=((s>>i)&1u)<<(g&4 ? 5*x+y : 5*y+x);
    }
    return out;
}
static int triple(Row row) {return !!(row&(row>>1)&(row>>2));}

/* Return the accumulated edge flags or -1 for a non-hit. */
static int eval(unsigned seed,unsigned horizon,unsigned *clocks) {
    Tile a={{0}},prev={{0}},older={{0}};
    for(int y=0;y<5;++y)a.r[5+y]=((seed>>(5*y))&31u)<<5;
    unsigned seen=0,escaped=0;
    *clocks=1;
    for(unsigned g=0;;++g) {
        ++*clocks;
        Row any=0,three=0;
        for(int y=0;y<15;++y) {
            any|=a.r[y];
            if(y>=2)three|=a.r[y]&a.r[y-1]&a.r[y-2];
        }
        seen|=(any&1)|(((any>>14)&1)<<1)|(!!a.r[0]<<2)|(!!a.r[14]<<3);
        if(escaped || (seen&3)==3 || (seen&12)==12 || (g && equal(a,prev)))return -1;
        if(g>=2 && equal(a,older)) {
            *clocks+=3;
            if(population((g&1)==(horizon&1) ? a : prev)!=3)return -1;
            *clocks+=8;
            return (int)seen;
        }
        if(g==horizon+2)return -1;
        escaped=triple(a.r[0])||triple(a.r[14])||(three&0x4001u);
        older=prev; prev=a; a=step(a);
    }
}

int main(int argc,char **argv) {
    if(argc!=3)return 2;
    unsigned limit=(unsigned)strtoul(argv[1],NULL,10), horizon=(unsigned)strtoul(argv[2],NULL,10);
    if(!limit || limit>(1u<<25) || horizon>65535)return 2;
    for(unsigned i=0;i<1u<<17;++i)free_lut[i]=scatter(i,free_pos,17);
    for(unsigned i=0;i<256;++i)ring_lut[i]=scatter(i,ring_pos,8);
    uint64_t max=0,checksum=0;
    unsigned hits=0;
    #pragma omp parallel for schedule(dynamic,1) reduction(max:max) reduction(+:hits,checksum)
    for(int n=0;n<32;++n) {
        uint64_t cycles=0;
        for(int k=0;k<43;++k)for(int c=0;c<4096;++c) {
            unsigned lane=(unsigned)n^(c&31)^((c>>5)&31)^(c>>10)^(k&31);
            unsigned seed=free_lut[(c<<5)|lane]|ring_lut[groups[k][0]];
            unsigned ticks;
            int edges=eval(seed,horizon,&ticks);
            cycles+=ticks;
            if(edges<0)continue;
            for(int g=0;g<8;++g)if((groups[k][1]>>g)&1) {
                if((edges & (1u<<(g&1))) || (edges & (4u<<((g>>1)&1))))continue;
                unsigned id=transform(seed,g);
                if(id<limit){++hits;checksum+=id;}
            }
        }
        if(cycles>max)max=cycles;
    }
    printf("{\"prefix\":%u,\"horizon\":%u,\"orbits_evolved\":5636096,\"hits\":%u,"
           "\"sum_ids\":%"PRIu64",\"expected_cycles\":%"PRIu64"}\n",
           limit,horizon,hits,checksum,max);
}
