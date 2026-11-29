#define _POSIX_C_SOURCE 200809L
#include "mmio.h"
#include "oscillator_verify.h"
#include <time.h>
#include <string.h>

/* Native synchronous submit, invoked while the Python session owns the board. */
static int transfer_mmio(volatile uint32_t *reg,uint32_t address,uint32_t edges,uint32_t joins,
                  uint32_t height,uint64_t *result,uint32_t *cycles) {
    struct timespec start,now;
    if(reg[1]&1) return -1;
    reg[2]=address; reg[3]=edges; reg[4]=joins; reg[5]=height;
    __sync_synchronize();
    reg[1]=1;
    clock_gettime(CLOCK_MONOTONIC,&start);
    uint32_t status;
    for(unsigned i=0;!((status=reg[1])&2);++i) {
        if((i&4095u)==4095u) {
            clock_gettime(CLOCK_MONOTONIC,&now);
            if(now.tv_sec-start.tv_sec>=6) return -2;
        }
    }
    if(status&4) return -3;
    *result=reg[6] | ((uint64_t)reg[7]<<32);
    *cycles=reg[8];
    return 0;
}

int transfer_submit(struct plan *p) {
    uint64_t raw[2]={0,1};
    p->cycles=0;
    for(unsigned i=0;i<p->programs;++i) {
        struct program code=p->code[i];
        uint32_t elapsed;
        int error=transfer_mmio(p->reg,code.address,code.edges,code.joins,
                                p->height,&raw[i],&elapsed);
        if(error) return error;
        p->cycles+=elapsed;
    }
    p->result=raw[0]-raw[1];
    return 0;
}

/* One bounded search slice. The PL keeps all DFS state across submissions. */
int frontier_step(volatile uint32_t *reg,uint32_t mode,uint32_t budget,
                  uint64_t on,uint64_t off,uint64_t *seed,uint32_t *cycles) {
    if(reg[1]&1)return -1;
    if(!(mode&65536)) {
        reg[9]=(uint32_t)on;reg[10]=(uint32_t)(on>>32);
        reg[11]=(uint32_t)off;reg[12]=(uint32_t)(off>>32);
    }
    reg[2]=mode;reg[3]=budget;
    __sync_synchronize();
    reg[1]=1;
    struct timespec begin,now;
    clock_gettime(CLOCK_MONOTONIC,&begin);
    uint32_t status;
    for(unsigned i=0;!((status=reg[1])&2);++i) {
        if((i&4095)==4095) {
            clock_gettime(CLOCK_MONOTONIC,&now);
            if(now.tv_sec-begin.tv_sec>=6)return -2;
        }
    }
    if(status&4)return -3;
    *cycles=reg[8];
    *seed=reg[6] | (uint64_t)reg[7]<<32;
    return (int)reg[13];
}

int frontier_verify(const uint8_t *table,unsigned w,unsigned h,unsigned p,
                    unsigned statorless,uint64_t on,uint64_t off,uint64_t seed) {
    return verify_oscillator(table,w,h,p,statorless,on,off,seed);
}

/* Cumulative results across non-overlapping slices of an orbit pipeline scan. */
int orbit_pipe_range(volatile uint32_t *reg,uint32_t mode,uint32_t size,
                     uint64_t on,uint64_t off,uint64_t *minimum,uint64_t *count,uint32_t *cycles) {
    int status=frontier_step(reg,mode,size,on,off,minimum,cycles);
    if(status>=0)*count=reg[15]|((uint64_t)reg[32]<<32);
    return status;
}

/* Compact 4x4 masks use one word per input; two ordered witnesses share one
   output word. A zero-length request constructs the resident PL index. */
int witness_index_submit(volatile uint32_t *reg,uint32_t mode,const uint32_t *pins,
                         unsigned count,uint16_t *out,uint32_t *cycles) {
    struct index_buffers batch={reg,mode,count,pins,out,0,NULL};
    if(!cycles)return -1;
    int rc=witness_batch_submit(&batch,NULL);
    *cycles=batch.cycles;
    return rc;
}

static uint64_t index_now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;
}

int witness_batch_submit(struct index_buffers *p,uint64_t *marks) {
    volatile uint32_t *reg=p->reg;
    unsigned count=p->count;
    struct index_dma_buffer *d=p->dma;
    if(count>128 || (count && (!p->pins || !p->seeds)) || (reg[1]&1))return -1;
    if(marks)marks[0]=index_now_ns();
    if(d) {
        if(!count || (d->address&4095))return -1;
        memcpy(d->data,p->pins,4*count);
        if(d->sync && d->sync(d->handle,d->bo,0,4*count,0))return -5;
        __sync_synchronize();
        reg[4]=d->address;reg[5]=1;
    } else for(unsigned i=0;i<count;i++)reg[256+i]=p->pins[i];
    reg[2]=p->mode;reg[3]=count;
    __sync_synchronize();
    if(marks)marks[1]=index_now_ns();
    reg[1]=1;
    uint32_t status;
    for(unsigned i=0;!((status=reg[1])&2);++i)if(i==10000000)return -2;
    if(d)reg[5]=0;
    if(marks)marks[2]=index_now_ns();
    if(status&4)return -4;
    if(d) {
        __sync_synchronize();
        if(d->sync && d->sync(d->handle,d->bo,1,2*count,512))return -5;
        memcpy(p->seeds,(char*)d->data+512,2*count);
    } else for(unsigned i=0;i<count;i+=2){
        uint32_t word=reg[384+i/2];
        p->seeds[i]=(uint16_t)word;
        if(i+1<count)p->seeds[i+1]=(uint16_t)(word>>16);
    }
    p->cycles=reg[8];
    if(marks)marks[3]=index_now_ns();
    return 0;
}

/* A count of zero loads the full histogram. Each batch returns through a
   contiguous AXI-Lite window; the PL validates every input mask. */
int marginal_submit(volatile uint32_t *reg,uint32_t address,const uint32_t *masks,
                    uint32_t count,uint32_t row_mask,uint64_t *out,uint32_t *cycles) {
    unsigned direct=(row_mask&512)!=0;
    row_mask&=255;
    if(count>128 || (reg[1]&1)) return -1;
    if(direct) {
        if(count!=1)return -1;
        reg[9]=masks[0];
        reg[10]=masks[1];
    } else {
        reg[2]=address;
        reg[3]=count ? (count+15)&~15u : 65536;
    }
    reg[4]=count;
    reg[5]=row_mask | (count ? 0 : 256) | (direct ? 512 : 0);
    __sync_synchronize();
    reg[1]=1;
    uint32_t status;
    for(uint32_t i=0;!((status=reg[1])&2);++i) if(i==10000000) return -2;
    if(status&4) {
        unsigned valid=row_mask | row_mask<<10;
        for(uint32_t i=0;i<count;++i)
            if((masks[2*i]&masks[2*i+1]) || ((masks[2*i]|masks[2*i+1])&~valid)) return -4;
        return -3;
    }
    for(uint32_t i=0;i<count;++i)
        out[i]=reg[256+2*i] | ((uint64_t)reg[257+2*i]<<32);
    *cycles=reg[8];
    return 0;
}

/* Each query includes four new rule words and the box/period selector. */
int signature_batch(volatile uint32_t *reg,const uint32_t *queries,uint32_t n,
                    uint32_t *answers,uint32_t *cycles) {
    for(uint32_t i=0;i<n;++i) {
        const uint32_t *q=queries+5*i;
        if(reg[1]&1) return -1;
        for(unsigned k=0;k<4;++k) reg[9+k]=q[k];
        reg[2]=q[4];
        __sync_synchronize();
        reg[1]=1;
        unsigned spins=0;
        while(!(reg[1]&2)) if(++spins==1000000) return -2;
        answers[i]=reg[6];
        cycles[i]=reg[8];
    }
    return 0;
}

static unsigned lower_bound(const uint32_t *tags,unsigned n,uint32_t value) {
    unsigned first=0;
    while(first<n) {
        unsigned mid=first+(n-first)/2;
        if(tags[mid]<value) first=mid+1;
        else n=mid;
    }
    return first;
}

static uint32_t swap_rows(uint32_t key) {
    return (key>>10)|((key&1023)<<10);
}

int seam_run(volatile uint32_t *reg,const struct seam_index *idx,const uint32_t *masks,
             unsigned count,unsigned cold,uint64_t *out,uint32_t *cycles) {
    for(unsigned i=0;i<count;++i) {
        uint32_t on=masks[2*i],off=masks[2*i+1],base=idx->base,edges=idx->edges,joins=idx->joins;
        uint32_t h=idx->height;
        if((on&off) || ((on|off)&~idx->all)) return -4;
        if(!cold || i) {
            uint32_t best=UINT32_MAX;
            for(unsigned order=0;order<2;++order) {
                uint32_t lo=order ? swap_rows(on) : on;
                uint32_t hi=idx->all^(order ? swap_rows(off) : off);
                uint32_t begin=lower_bound(idx->tags[order],idx->n,lo)&~15u;
                uint32_t end=(lower_bound(idx->tags[order],idx->n,hi+1)+15)&~15u;
                uint32_t span=end-begin;
                // A sentinel PAD burst after each sorted array handles empty intervals.
                if(!span) {begin=idx->joins;span=16;}
                if(span<best) {
                    best=span;
                    base=(order ? idx->alternate : idx->base+8*idx->edges)+8*begin;
                }
            }
            edges=0;joins=best;h|=128;
        }
        reg[9]=on;reg[10]=off;
        int status=transfer_mmio(reg,base,edges,joins,h,out+i,cycles+i);
        if(status) return status;
    }
    return 0;
}
