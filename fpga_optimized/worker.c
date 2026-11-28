/* Persistent benchmark worker. The requested overlay must already be loaded. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

int p4_run(volatile uint32_t *, uint32_t, uint32_t[5]);

static unsigned choose(unsigned n, unsigned k) {
    unsigned result=1;
    for(unsigned i=1;i<=k;++i) result=result*(n+1-i)/i;
    return result;
}

int main(int argc, char **argv) {
    if(argc!=5) return 2;
    char *end;
    unsigned long count=strtoul(argv[1],&end,10);
    if(*end || (count!=(1u<<20) && count!=(1u<<25))) return 2;
    unsigned long pop=strtoul(argv[2],&end,10);
    if(*end || pop>5 || strcmp(argv[3],"0") || strcmp(argv[4],"1")) return 2;
    unsigned h5=count==(1u<<25);
    int lock=open("/tmp/pynq-life-search.lock",O_CREAT|O_RDWR,0666);
    if(lock<0 || flock(lock,LOCK_EX)) {perror("search lock"); return 1;}
    int fd=open("/dev/mem",O_RDWR|O_SYNC);
    if(fd<0) {perror("/dev/mem");return 1;}
    volatile uint32_t *regs=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0x43c00000);
    if(regs==MAP_FAILED || regs[0]!=0x50345331) {
        fprintf(stderr,"P4 overlay is not loaded\n"); return 1;
    }
    const char *mode=getenv("LIFE_BENCH_PERSIST");
    int persistent=mode && !strcmp(mode,"1");
    if(persistent) {puts("READY");fflush(stdout);}
    do {
        if(persistent) {
            char command[16];
            if(!fgets(command,sizeof(command),stdin)) break;
            command[strcspn(command,"\r\n")]=0;
            if(strcmp(command,"GO")) return 2;
        }
        struct timespec a,b;
        uint32_t r[5];
        clock_gettime(CLOCK_MONOTONIC,&a);
        int status=p4_run(regs,h5|(pop<<1),r);
        clock_gettime(CLOCK_MONOTONIC,&b);
        if(status) {errno=-status;perror("P4 search");return 1;}
        double elapsed=b.tv_sec-a.tv_sec + (b.tv_nsec-a.tv_nsec)*1e-9;
        uint64_t sum=r[1]+((uint64_t)r[2]<<32);
        unsigned eligible=pop?choose(h5?25:20,pop):(unsigned)count-1;
        printf("{\"eligible\":%u,\"hits\":%u,\"sum_ids\":%" PRIu64
               ",\"cycles\":%u,\"representatives\":%u,\"worker_seconds\":%.9f}\n",
               eligible,r[0],sum,r[3],r[4],elapsed);
        fflush(stdout);
    } while(persistent);
    munmap((void *)regs,4096);close(fd);close(lock);
    return ferror(stdin)!=0;
}
