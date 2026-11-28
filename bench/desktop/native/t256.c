/* Desktop reference for the production CPU query on seeds [0, count). */
#define _POSIX_C_SOURCE 200809L
#include "../../../cpu/life_cpu.c"
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

enum { BLOCK_SIZE = 4096 };

static int run(unsigned count, unsigned shard, unsigned workers) {
    struct timespec start, end;
    if (clock_gettime(CLOCK_MONOTONIC, &start)) return 1;
    Query q = {.stride=1, .seed_mask=SEED_BITS, .transient=256, .period=2,
               .min_pop=3, .max_pop=3, .primitive=1};
    uint32_t ids[BLOCK_SIZE];
    unsigned processed=0, hits=0;
    uint64_t sum_ids=0;
    /* Assign alternating blocks to balance dense and sparse initial regions. */
    for (uint64_t pos=(uint64_t)shard*BLOCK_SIZE; pos<count;
         pos+=(uint64_t)workers*BLOCK_SIZE) {
        q.first=(unsigned)pos;
        q.count=count-q.first < BLOCK_SIZE ? count-q.first : BLOCK_SIZE;
        Result batch={0};
        life_cpu_scan(&q, ids, q.count, &batch);
        if (batch.samples!=batch.hits || batch.state_trials!=q.count) return 1;
        for (unsigned i=0; i<batch.samples; ++i) sum_ids+=ids[i];
        hits+=batch.hits;
        processed+=q.count;
    }
    if (clock_gettime(CLOCK_MONOTONIC, &end)) return 1;
    double elapsed=end.tv_sec-start.tv_sec + (end.tv_nsec-start.tv_nsec)*1e-9;
    printf("{\"eligible\":%u,\"hits\":%u,\"sum_ids\":%" PRIu64
           ",\"worker_seconds\":%.9f}\n",processed,hits,sum_ids,elapsed);
    fflush(stdout);
    return 0;
}

static int parse_unsigned(const char *text, unsigned *value) {
    char *end;
    errno=0;
    unsigned long n=strtoul(text,&end,10);
    if (errno || *text<'0' || *text>'9' || *end || n>UINT32_MAX) return 0;
    *value=(unsigned)n;
    return 1;
}

int main(int argc, char **argv) {
    unsigned count, mode, shard, workers;
    if (argc!=5 || !parse_unsigned(argv[1],&count) || !parse_unsigned(argv[2],&mode)
        || !parse_unsigned(argv[3],&shard) || !parse_unsigned(argv[4],&workers)
        || !count || count>MOD || mode!=256 || !workers || shard>=workers) return 2;
    const char *flag=getenv("LIFE_BENCH_PERSIST");
    if (!flag || strcmp(flag,"1")) return run(count,shard,workers);
    puts("READY");
    fflush(stdout);
    char command[16];
    while (fgets(command,sizeof(command),stdin)) {
        command[strcspn(command,"\r\n")]=0;
        if (strcmp(command,"GO")) return 2;
        if (run(count,shard,workers)) return 1;
    }
    return ferror(stdin) ? 1 : 0;
}
