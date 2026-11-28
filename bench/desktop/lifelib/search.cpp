// Workstation search using the unmodified lifelib B3/S23 SIMD tile kernels.
#include "avxlife/lifelogic/iterators_b3s23.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

namespace {
constexpr unsigned universe = 1u << 25;
using Four = std::array<unsigned, 4>;
using Clock = std::chrono::steady_clock;

// Seeds occupy x,y in [7,11] or [20,24]. Opposite bands are 9 cells
// apart: no radius-4 dependence cone can see two seeds at once.
// The independently computed support_check.py bounds all possible cells
// at generation four to [-3,7]^2 relative to each 5x5 seed origin.
// Thus the complete four answers fit the central 24x24 valid region.
unsigned matches(const Four& seeds, unsigned *other_directions=nullptr) {
    alignas(64) uint32_t rows[32] = {}, scratch[32];
    for (unsigned band = 0; band < 2; ++band) {
        for (unsigned y = 0; y < 5; ++y) {
            const unsigned left = (seeds[2*band] >> (5*y)) & 31;
            const unsigned right = (seeds[2*band+1] >> (5*y)) & 31;
            rows[7 + band*13 + y] = (left << 7) | (right << 20);
        }
    }
    // Both upstream operations advance two generations. Each discards a
    // two-cell rim on every side, yielding successively 28x28 and 24x24.
#ifdef __AVX512F__
    b3s23::iterate_avx512_32_28(rows,scratch,nullptr,nullptr,nullptr,false);
    b3s23::iterate_avx512_28_24(rows+2,scratch+2,nullptr,nullptr,nullptr,false);
#elif defined(__AVX2__)
    b3s23::iterate_avx2_32_28(rows,scratch,nullptr,nullptr,nullptr,false);
    b3s23::iterate_avx2_28_24(rows+2,scratch+2,nullptr,nullptr,nullptr,false);
#else
#error Build on an x86-64 host with AVX2 or AVX-512 using -march=native
#endif
    unsigned first_hits = 0;
    for (unsigned direction = 0; direction < (other_directions ? 4u : 1u); ++direction) {
        unsigned hits = 0;
        for (unsigned band = 0; band < 2; ++band) {
            unsigned diff = 0;
            const unsigned top = 4 + band * 12;
            const unsigned first_target_row = ((direction & 2) ? 6 : 8) + band * 13;
            for (unsigned y = top; y < top + 12; ++y) {
                unsigned expected = 0;
                if (y >= first_target_row && y < first_target_row + 5) {
                    const unsigned shift = 5 * (y - first_target_row);
                    expected = (((seeds[2 * band] >> shift) & 31) << ((direction & 1) ? 6 : 8)) |
                               (((seeds[2 * band + 1] >> shift) & 31) << ((direction & 1) ? 19 : 21));
                }
                diff |= rows[y] ^ expected;
            }
            if (!(diff & (0xfffu << 4)))
                hits |= 1u << (2 * band);
            if (!(diff & (0xfffu << 16)))
                hits |= 2u << (2 * band);
        }
        if (other_directions)
            other_directions[direction] = hits;
        if (!direction)
            first_hits = hits;
    }
    return first_hits;
}

unsigned choose(unsigned n, unsigned k) {
    if (n<k) return 0;
    unsigned long long r=1;
    for (unsigned j=1; j<=k; ++j) r=r*(n-j+1)/j;
    return static_cast<unsigned>(r);
}

// Count weight-five integers strictly below the given exclusive upper bound.
unsigned five_count(unsigned bound) {
    unsigned n=0, left=5;
    for (int i=25; i>=0; --i) if ((bound >> i) & 1) {
        n += choose(i,left);
        if (!left) break;
        --left;
    }
    return n;
}

unsigned five_unrank(unsigned rank) {
    unsigned seed=0;
    int position=24;
    for (unsigned left=5; left; --left) {
        while (choose(position,left)>rank) --position;
        seed |= 1u << position;
        rank -= choose(position,left);
        --position;
    }
    return seed;
}

unsigned next_five(unsigned seed) {
    unsigned low=seed & -seed, next=seed+low;
    return next | (((next^seed)>>2)/low);
}

void run(unsigned count, unsigned pop, unsigned shard, unsigned workers) {
    const auto start=Clock::now();
    const uint64_t total=pop ? five_count(count) : count-1;
    const unsigned begin=total*shard/workers, end=total*(shard+1ull)/workers;
    unsigned hits=0;
    uint64_t sum_ids=0;
    if (begin<end) {
        unsigned seed=pop ? five_unrank(begin) : begin+1;
        for (unsigned ordinal=begin; ordinal<end;) {
            Four seeds{};
            const unsigned size=std::min(4u,end-ordinal);
            for (unsigned i=0; i<size; ++i) {
                seeds[i]=seed;
                seed=pop ? next_five(seed) : seed+1;
            }
            const unsigned result=matches(seeds);
            for (unsigned i=0; i<size; ++i) if (result & (1u << i)) {
                ++hits;
                sum_ids+=seeds[i];
            }
            ordinal+=size;
        }
    }
    const double seconds=std::chrono::duration<double>(Clock::now()-start).count();
    std::printf("{\"eligible\":%u,\"hits\":%u,\"sum_ids\":%" PRIu64
                ",\"worker_seconds\":%.9f}\n",end-begin,hits,sum_ids,seconds);
    std::fflush(stdout);
}
}

int main(int argc,char** argv) {
    if (argc!=5) return 2;
    const unsigned count=std::strtoul(argv[1],nullptr,10), pop=std::strtoul(argv[2],nullptr,10);
    const unsigned shard=std::strtoul(argv[3],nullptr,10), workers=std::strtoul(argv[4],nullptr,10);
    if (!count || count>universe || (pop!=0 && pop!=5) || !workers || shard>=workers) return 2;
    const char* persist=std::getenv("LIFE_BENCH_PERSIST");
    if (persist && std::strcmp(persist,"1")==0) {
        std::puts("READY");
        std::fflush(stdout);
        std::string command;
        while (std::getline(std::cin,command)) {
            if (command!="GO") return 2;
            run(count,pop,shard,workers);
        }
    } else run(count,pop,shard,workers);
}
