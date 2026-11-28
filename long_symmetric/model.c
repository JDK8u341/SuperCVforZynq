/* Independent desktop check using the original CPU bitboard evolution. */
#define LIFE_SCALAR 1
#include "../cpu/life_cpu.c"
#include <stdio.h>
#include <inttypes.h>
#include <stdlib.h>

static unsigned eval(unsigned seed,unsigned horizon,unsigned *clocks) {
    Tile a = {{0}}, prev = {{0}}, older = {{0}};
    for (int y=0;y<5;++y) a.r[5+y]=((seed>>(5*y)) & 31u)<<5;
    *clocks = 1; /* LOAD */
    for (unsigned g=0;;++g) {
        ++*clocks; /* RUN at g */
        if (edge(a) || (g && equal(a,prev))) return 0;
        if (g>=2 && equal(a,older)) {
            *clocks += 3;
            return population((g&1)==(horizon&1) ? a : prev)==3;
        }
        if (g==horizon+2) return 0;
        older=prev; prev=a; a=step(a);
    }
}

int main(int argc,char **argv) {
    if (argc!=3) return 2;
    unsigned limit=(unsigned)strtoul(argv[1],NULL,10), horizon=(unsigned)strtoul(argv[2],NULL,10);
    if (!limit || limit>(1u<<25) || horizon>65535) return 2;
    unsigned up[1024]={0},low[1024]={0},diag[32]={0};
    for (int i=0;i<1024;++i) {
        int k=0;
        for(int y=0;y<5;++y) for(int x=y+1;x<5;++x,++k) {
            up[i]|=((i>>k)&1u)<<(5*y+x);
            low[i]|=((i>>k)&1u)<<(5*x+y);
        }
    }
    for(int i=0;i<32;++i) for(int j=0;j<5;++j) diag[i]|=((i>>j)&1u)<<(6*j);
    uint64_t ticks[32]={0},sums[32]={0};
    unsigned counts[32]={0},triples[32]={0};
    #pragma omp parallel for schedule(dynamic,1)
    for(int n=0;n<32;++n) {
        uint64_t clocks=0,sum=0;
        unsigned hits=0,reps=0;
        for(int a=0;a<1024;++a) for(int b=0;b<=a;++b) {
            unsigned d=diag[n^(a&31)^(a>>5)^(b&31)^(b>>5)];
            unsigned s=up[a]|low[b]|d, t=up[b]|low[a]|d;
            unsigned c=1;
            if (s<limit || t<limit) {
                ++reps;
                if(eval(s,horizon,&c)) {
                    if(s<limit) {++hits;sum+=s;}
                    if(t<limit && a!=b) {++hits;sum+=t;}
                }
            }
            clocks+=c;
        }
        ticks[n]=clocks;sums[n]=sum;counts[n]=hits;triples[n]=reps;
    }
    uint64_t total=0,max=0;
    unsigned all=0,reps=0;
    for (int i=0;i<32;++i) {
        if(ticks[i]>max) max=ticks[i];
        total+=sums[i];all+=counts[i];reps+=triples[i];
    }
    printf("{\"prefix\":%u,\"horizon\":%u,\"orbits_evolved\":%u,\"hits\":%u,"
           "\"sum_ids\":%"PRIu64",\"expected_cycles\":%"PRIu64"}\n",
           limit,horizon,reps,all,total,max);
}
