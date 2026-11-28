/* Poll the non-DMA PYNQ Life mailbox and emit candidate IDs in search order.
 * A bounded-duration call returns to Python so timeouts and Ctrl-C can unwind
 * the job. Only one 32 KiB staging buffer is used regardless of hit count.
 */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <time.h>
#include <unistd.h>

enum { CONTROL=1, GROUP_BASE=9, GROUP_MASK=10, BUFFER_WORDS=8192 };

static inline unsigned read_mmio(volatile uint32_t *regs, unsigned index) {
    return regs[index];
}

static inline void ack_group(volatile uint32_t *regs) {
    /* The read pair must complete before the ACK can release the mailbox. */
    __sync_synchronize();
    regs[CONTROL] = 2;
    __sync_synchronize();
}

static uint64_t monotonic_ns(struct timespec now) {
    return (uint64_t)now.tv_sec * 1000000000u + (uint32_t)now.tv_nsec;
}

static int write_words(int fd, const uint32_t *words, unsigned used) {
    const uint8_t *next = (const uint8_t *)words;
    size_t left = (size_t)used * sizeof(*words);
    while (left) {
        ssize_t amount = write(fd, next, left);
        if (amount < 0) {
            if (errno == EINTR) continue;
            return -errno;
        }
        if (!amount) return -EIO;
        next += amount;
        left -= (size_t)amount;
    }
    return 0;
}

/* Return 1 on DONE, 0 on slice expiration, or negative errno on failure.
 * added reports the number of words successfully written by this call.
 */
int life_capture_slice(volatile uint32_t *regs, int fd, uint32_t stride,
                       uint32_t lanes, uint32_t slice_ms, uint32_t *added) {
    if (regs == NULL || added == NULL || fd < 0 || !lanes || lanes > 32 || !slice_ms)
        return -EINVAL;
    uint32_t words[BUFFER_WORDS];
    uint32_t valid_mask = lanes == 32 ? UINT32_MAX : (1u << lanes) - 1;
    unsigned used = 0, polls = 0;
    int done = 0;
    struct timespec now;
    *added = 0;
    if (clock_gettime(CLOCK_MONOTONIC, &now) < 0) return -errno;
    uint64_t end = monotonic_ns(now) + (uint64_t)slice_ms * 1000000u;
    for (;;) {
        uint32_t status = read_mmio(regs, CONTROL);
        if (status & 2) {
            uint32_t base = read_mmio(regs, GROUP_BASE);
            uint32_t mask = read_mmio(regs, GROUP_MASK);
            if (!(status & 1) || (status & 4) || !mask || (mask & ~valid_mask))
                return -EPROTO;
            ack_group(regs);
            while (mask) {
                unsigned lane = (unsigned)__builtin_ctz(mask);
                uint32_t seed = (base + lane * stride) & 0x01ffffffu;
#if __BYTE_ORDER__ == __ORDER_BIG_ENDIAN__
                seed = __builtin_bswap32(seed);
#endif
                words[used++] = seed;
                mask &= mask - 1;
            }
            /* Reserve one complete group so the inner loop never overruns. */
            if (BUFFER_WORDS - used < lanes) {
                int rc = write_words(fd, words, used);
                if (rc < 0) return rc;
                *added += used;
                used = 0;
            }
        } else if (status & 4) {
            done = 1;
            break;
        } else if (!(status & 1)) {
            return -EPROTO;
        }
        if (++polls == 256) {
            polls = 0;
            if (clock_gettime(CLOCK_MONOTONIC, &now) < 0) return -errno;
            if (monotonic_ns(now) >= end) break;
        }
    }
    int rc = write_words(fd, words, used);
    if (rc < 0) return rc;
    *added += used;
    return done;
}
