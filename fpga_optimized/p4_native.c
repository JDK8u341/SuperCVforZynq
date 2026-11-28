#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <stdint.h>
#include <time.h>

/* Device memory is mapped strongly ordered, as in the PYNQ MMIO driver. */
static int wait_status(volatile uint32_t *regs, uint32_t mask, uint32_t wanted) {
    struct timespec start, now;
    if (clock_gettime(CLOCK_MONOTONIC, &start)) return -errno;
    while ((regs[1] & mask) != wanted) {
        for (unsigned poll=0; poll<256; ++poll)
            if ((regs[1] & mask) == wanted) return 0;
        if (clock_gettime(CLOCK_MONOTONIC, &now)) return -errno;
        if (now.tv_sec - start.tv_sec > 2) return -ETIMEDOUT;
    }
    return 0;
}

int p4_run(volatile uint32_t *regs, uint32_t config, uint32_t result[5]) {
    if (regs[0] != 0x50345331) return -ENODEV;
    int rc=wait_status(regs,1,0);
    if(rc) return rc;
    regs[2]=config;
    regs[1]=1;
    rc=wait_status(regs,3,2);
    if(rc) return rc;
    for(unsigned i=0;i<5;++i) result[i]=regs[3+i];
    return 0;
}

/* The active Python lease verified the device ID. Avoid extra diagnostics
 * and timestamps on the short synchronous count/checksum return path. */
int p4_run_pair(volatile uint32_t *regs,uint32_t config,uint32_t result[3]) {
    if(regs[1]&1) {
        int rc=wait_status(regs,1,0);
        if(rc) return rc;
    }
    regs[2]=config;regs[1]=1;
    unsigned i=0;
    while(i<8192 && (regs[1]&3)!=2) ++i;
    if(i==8192) {
        int rc=wait_status(regs,3,2);
        if(rc) return rc;
    }
    result[0]=regs[3];result[1]=regs[4];result[2]=regs[5];
    return 0;
}

/* Return -ENOSPC if some lane recorded more matches than its local witness
 * memory. Count and checksum stay exact. Caller can use the software path. */
int p4_ids(volatile uint32_t *regs, uint32_t *out, uint32_t capacity) {
    unsigned written=0;
    for(unsigned lane=0;lane<regs[11];++lane) {
        regs[8]=lane<<8;
        unsigned n=regs[10];
        if(n>64 || n>capacity-written) return -ENOSPC;
        for(unsigned j=0;j<n;++j) {
            regs[8]=lane<<8|j;
            out[written++]=regs[9];
        }
    }
    return (int)written;
}

typedef struct {uint32_t n; uint64_t sum;} Aggregate;

/* Count every member < end of the cube specified by fixed one and free bits. */
static Aggregate below(uint32_t end,uint32_t one,uint32_t free_bits) {
    Aggregate a={0,0};
    uint32_t prefix=0;
    for(int i=25;i>=0;--i) {
        uint32_t b=1u<<i;
        if(end&b) {
            if(!(one&b)) {
                uint32_t low=free_bits&(b-1);
                uint32_t n=1u<<__builtin_popcount(low);
                a.n+=n;
                a.sum+=((uint64_t)(prefix+(one&(b-1)))*n)+(((uint64_t)low*n)>>1);
            }
            if(!((one|free_bits)&b)) break;
            prefix|=b;
        } else if(one&b) break;
    }
    return a;
}

static void interval(Aggregate *result,uint32_t lo,uint32_t hi,uint32_t one,uint32_t free_bits) {
    Aggregate left=below(lo,one,free_bits),right=below(hi,one,free_bits);
    result->n+=right.n-left.n;
    result->sum+=right.sum-left.sum;
}

/* Fast host-side filter of an FPGA-proven candidate list. Nonunit strides
 * are only admitted by the Python API when seed -> pattern is injective. */
int p4_lift(const uint32_t *ids,uint32_t n,const uint32_t q[9],uint32_t out[3]) {
    const uint32_t mod=1u<<25, first=q[0],count=q[1],stride=q[2],fixed=q[3],
                   variable=q[4],on=q[5],off=q[6],min_pop=q[7],max_pop=q[8];
    uint32_t d=stride&-stride,odd=stride/d,inv=1;
    for(int i=0;i<5;++i) inv*=2-odd*inv;
    Aggregate result={0,0};
    unsigned has_empty=min_pop==0;
    for(uint32_t i=0;i<n+has_empty;++i) {
        uint32_t s=(i<n)?ids[i]:0;
        unsigned pop=__builtin_popcount(s);
        if(pop<min_pop || pop>max_pop || (s&fixed)!=fixed ||
           (s&~(fixed|variable)) || (s&on)!=on || (s&off)) continue;
        if(stride!=1) {
            uint32_t delta=(s-first)&(mod-1);
            if(!(delta&(d-1)) && (((delta/d)*inv)&(mod/d-1))<count) {
                ++result.n;result.sum+=s;
            }
        } else {
            uint32_t end=first+count,one=s&variable,free_bits=(mod-1)^variable;
            interval(&result,first,end<mod?end:mod,one,free_bits);
            if(end>mod) interval(&result,0,end-mod,one,free_bits);
        }
    }
    out[0]=result.n;out[1]=(uint32_t)result.sum;out[2]=(uint32_t)(result.sum>>32);
    return 0;
}
