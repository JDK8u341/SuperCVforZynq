/* Count+checksum transaction for an already mapped, exclusively locked core. */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <time.h>

static double monotonic(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC,&ts);
    return ts.tv_sec + ts.tv_nsec*1e-9;
}

int orbit_count(volatile uint32_t *regs,uint32_t count,uint32_t horizon,
                double seconds,uint64_t result[3]) {
    if(!count || count>(1u<<25) || horizon>65535 || regs[12]!=32 ||
       (regs[0]!=0x53594d32u && regs[0]!=0x44344f31u) || (regs[1]&1u))return -1;
    double deadline=monotonic()+seconds;
    regs[2]=count;
    regs[3]=horizon;
    regs[4]=0;
    __sync_synchronize();
    regs[1]=1;
    __sync_synchronize();
    struct timespec pause={0,40000};
    while(!(regs[1]&2u)) {
        if(monotonic()>deadline) {
            regs[1]=4;
            __sync_synchronize();
            return -2;
        }
        nanosleep(&pause,NULL);
    }
    uint64_t hits=0,total=0;
    for(uint32_t i=0;i<32;++i) {
        regs[5]=i;
        __sync_synchronize();
        hits+=regs[8];
        uint64_t lo=regs[9];
        total+=lo+((uint64_t)regs[10]<<32);
    }
    result[0]=hits;
    result[1]=total;
    result[2]=regs[7];
    return 0;
}
