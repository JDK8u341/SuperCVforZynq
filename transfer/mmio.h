#ifndef SUPERCV_TRANSFER_MMIO_H
#define SUPERCV_TRANSFER_MMIO_H
#include <stdint.h>
#include <stddef.h>

struct program {
    uint32_t address,edges,joins;
};
struct plan {
    volatile uint32_t *reg;
    uint32_t height,programs;
    struct program code[2];
    uint64_t result;
    uint32_t cycles;
};

int transfer_submit(struct plan *p);
int frontier_step(volatile uint32_t *,uint32_t,uint32_t,uint64_t,uint64_t,uint64_t *,uint32_t *);
int frontier_verify(const uint8_t *,unsigned,unsigned,unsigned,unsigned,uint64_t,uint64_t,uint64_t);
int orbit_pipe_range(volatile uint32_t *,uint32_t,uint32_t,uint64_t,uint64_t,uint64_t *,uint64_t *,uint32_t *);
int witness_index_submit(volatile uint32_t *,uint32_t,const uint32_t *,unsigned,uint16_t *,uint32_t *);
typedef int (*index_sync_fn)(void *,unsigned,int,size_t,size_t);
struct index_dma_buffer {
    void *data,*handle;
    uint32_t address,bo;
    index_sync_fn sync;
};
struct index_buffers {
    volatile uint32_t *reg;
    uint32_t mode,count;
    const uint32_t *pins;
    uint16_t *seeds;
    uint32_t cycles;
    struct index_dma_buffer *dma;
};
int witness_batch_submit(struct index_buffers *,uint64_t *);
int marginal_submit(volatile uint32_t *,uint32_t,const uint32_t *,uint32_t,uint32_t,
                    uint64_t *,uint32_t *);
int signature_batch(volatile uint32_t *reg,const uint32_t *queries,uint32_t n,
                    uint32_t *answers,uint32_t *cycles);
struct seam_index {
    uint32_t base,edges,joins,alternate,n,all,height;
    const uint32_t *tags[2];
};
int seam_run(volatile uint32_t *,const struct seam_index *,const uint32_t *,
             unsigned,unsigned,uint64_t *,uint32_t *);
#endif
