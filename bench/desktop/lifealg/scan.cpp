// The four evolution steps execute Rokicki's unchanged upstream AVX23 kernel.
#include "avx23.cpp"
#include <array>
#include <chrono>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#ifdef _WIN32
#include <malloc.h>
#endif

void registerAlgo(const char *, lifealgofactory *) {}  // CLI registry unused.

namespace {
constexpr unsigned across = 16, down = 16, pitch = 16, batch = across * down;
constexpr unsigned row_count = down * pitch;

lifeword* allocate_rows() {
    constexpr size_t bytes = sizeof(lifeword) * (row_count + 1);
#ifdef _WIN32
    return static_cast<lifeword*>(_aligned_malloc(bytes, 32));
#else
    return static_cast<lifeword*>(std::aligned_alloc(32, bytes));
#endif
}

void free_rows(lifeword* rows) {
#ifdef _WIN32
    _aligned_free(rows);
#else
    std::free(rows);
#endif
}

unsigned choose(unsigned n, unsigned k) {
    if (k > n) return 0;
    unsigned r = 1;
    for (unsigned i = 1; i <= k; ++i) r = r * (n - i + 1) / i;
    return r;
}

// Count five-set-bit integers < end. The partition boundaries are ordinal
// boundaries, so every process has a balanced share even after filtering.
unsigned eligible_below(unsigned end) {
    unsigned count = 0, to_place = 5;
    for (int bit=25; bit>=0; --bit) if ((end>>bit)&1) {
        count += choose(bit, to_place);
        if (to_place == 0) break;
        --to_place;
    }
    return count;
}

unsigned unrank_five(unsigned rank) {
    unsigned seed = 0;
    int bit = 24;
    for (unsigned k = 5; k; --k) {
        while (choose(bit, k) > rank) --bit;
        rank -= choose(bit, k);
        seed |= 1u << bit--;
    }
    return seed;
}

struct Result {
    unsigned eligible = 0, hits = 0;
    uint64_t sum_ids = 0;
};

class Engine {
    avx23algo life;
public:
    Engine() {
        life.init(256, row_count);
        // Upstream's calloc has no C++ alignment guarantee for __m256i.
        // Retain its kernel/shift initialization and use SIMD-aligned buffers.
        std::free(life.u0);
        std::free(life.u1);
        life.u0 = allocate_rows();
        life.u1 = allocate_rows();
        if (!life.u0 || !life.u1) std::abort();
    }
    ~Engine() { free_rows(life.u0); free_rows(life.u1); }

    void evaluate(const std::array<unsigned, batch>& seeds, unsigned size, Result& result,
                  unsigned *directions=nullptr) {
        alignas(32) uint16_t expected[down][5][across] = {};
        unsigned bands = (size + across - 1) / across;
        life.h = bands * pitch;
        life.wh = life.h;
        std::memset(life.u0, 0, life.h * sizeof(lifeword));
        // The two unwritten outer rows of either ping-pong buffer must be zero.
        life.u1[0] = life.u1[life.h - 1] = _mm256_setzero_si256();
        for (unsigned i = 0; i < size; ++i) {
            for (unsigned y = 0; y < 5; ++y)
                expected[i/across][y][i%across] = ((seeds[i] >> (5*y)) & 31u) << 6;
        }
        for (unsigned band = 0; band < bands; ++band) {
            for (unsigned y = 0; y < 5; ++y) {
                __m256i row;
                std::memcpy(&row, expected[band][y], sizeof(row));
                life.u0[band*pitch + 5 + y] = _mm256_srli_epi16(row, 1);
            }
        }
        for (unsigned t = 0; t < 4; ++t) {
            life.nextstep(0, 1, 0);
            life.swap();
        }
        for (unsigned band = 0; band < bands; ++band) {
            __m256i differences = _mm256_setzero_si256();
            for (unsigned d = 0; d < (directions ? 4u : 1u); ++d) {
                differences = _mm256_setzero_si256();
                unsigned top = (d & 2) ? 4 : 6;
                for (unsigned y = 0; y < pitch; ++y) {
                    __m256i want = _mm256_setzero_si256();
                    if (y >= top && y < top + 5)
                        std::memcpy(&want, expected[band][y - top], sizeof(want));
                    if (d & 1)
                        want = _mm256_srli_epi16(want, 2);
                    differences |= life.u0[band * pitch + y] ^ want;
                }
                __m256i equal = _mm256_cmpeq_epi16(differences, _mm256_setzero_si256());
                unsigned mask = static_cast<unsigned>(_mm256_movemask_epi8(equal)) & 0x55555555u;
                while (mask) {
                    unsigned i = band * across + __builtin_ctz(mask) / 2;
                    if (i < size) {
                        if (directions)
                            directions[i] |= 1u << d;
                        else {
                            ++result.hits;
                            result.sum_ids += seeds[i];
                        }
                    }
                    mask &= mask - 1;
                }
            }
        }
    }
};

Result search(unsigned end, unsigned pop, unsigned shard, unsigned workers) {
    Engine engine;
    unsigned all = pop ? eligible_below(end) : end - 1;
    unsigned first = static_cast<uint64_t>(all) * shard / workers;
    unsigned last = static_cast<uint64_t>(all) * (shard + 1) / workers;
    std::array<unsigned, batch> seeds;
    Result result;
    result.eligible = last - first;
    if (first == last) return result;
    unsigned seed = pop ? unrank_five(first) : first + 1, size = 0;
    for (unsigned i = first; i < last; ++i) {
        seeds[size++] = seed;
        if (size == batch || i+1 == last) {
            engine.evaluate(seeds, size, result);
            size = 0;
        }
        if (pop) {
            unsigned low = seed & -seed, raised = seed + low;
            seed = raised | (((raised ^ seed) >> 2) / low);
        } else ++seed;
    }
    return result;
}
} // namespace

int main(int argc, char **argv) {
    if (argc != 5) return 2;
    unsigned count = std::strtoul(argv[1], nullptr, 10), pop = std::strtoul(argv[2], nullptr, 10);
    unsigned shard = std::strtoul(argv[3], nullptr, 10), workers = std::strtoul(argv[4], nullptr, 10);
    if (!count || count > (1u<<25) || (pop && pop != 5) || !workers || shard >= workers) return 2;
    const char *flag = std::getenv("LIFE_BENCH_PERSIST");
    bool persist = flag && std::strcmp(flag,"1") == 0;
    if (persist) { std::puts("READY"); std::fflush(stdout); }
    do {
        if (persist) {
            char command[16];
            if (!std::fgets(command, sizeof(command), stdin)) break;
            command[std::strcspn(command, "\r\n")] = 0;
            if (std::strcmp(command, "GO")) return 2;
        }
        auto begin = std::chrono::steady_clock::now();
        Result result = search(count, pop, shard, workers);
        double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now()-begin).count();
        std::printf("{\"eligible\":%u,\"hits\":%u,\"sum_ids\":%" PRIu64 ",\"worker_seconds\":%.9f}\n",
                    result.eligible, result.hits, result.sum_ids, seconds);
        std::fflush(stdout);
    } while (persist);
}
