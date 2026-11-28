// Board benchmark of Golly QuickLife on the same finite 5x5 seed workload.
// Build against the unmodified gollybase sources listed in build_quicklife.sh.
#include "qlifealgo.h"
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>

constexpr unsigned side = 16, columns = 32, batch = columns * 32;
constexpr unsigned universe = 1u << 25;

// Every seed starts in [5,9]^2. In four steps none can reach a tile edge.
// A 16-cell grid pitch is therefore sufficient even on Golly's infinite plane.
unsigned evaluate(const std::vector<unsigned>& seeds) {
    qlifealgo world;
    if (world.setrule("B3/S23")) std::abort();
    for (unsigned i = 0; i < seeds.size(); ++i) {
        int ox = (i % columns) * side + 5, oy = (i / columns) * side + 5;
        for (unsigned bits = seeds[i]; bits; bits &= bits - 1) {
            int p = __builtin_ctz(bits);
            world.setcell(ox + p % 5, oy + p / 5, 1);
        }
    }
    world.endofpattern();
    world.setIncrement(4);
    world.step();
    unsigned hits = 0;
    for (unsigned i = 0; i < seeds.size(); ++i) {
        int ox = (i % columns) * side, oy = (i / columns) * side;
        unsigned bits = seeds[i];
        for (; bits; bits &= bits - 1) {
            int p = __builtin_ctz(bits);
            if (!world.getcell(ox + 6 + p % 5, oy + 6 + p / 5)) break;
        }
        if (bits) continue;
        // All required cells are alive. Count any additional live cells in this tile.
        unsigned pop = 0;
        for (int y = 1; y <= 13; ++y)
            for (int x = 1; x <= 13; ++x) pop += world.getcell(ox + x, oy + y);
        if (pop == static_cast<unsigned>(__builtin_popcount(seeds[i]))) ++hits;
    }
    return hits;
}

int main(int argc, char** argv) {
    if (argc != 5) return 2;
    unsigned count = std::strtoul(argv[1], nullptr, 10), pop = std::atoi(argv[2]);
    unsigned shard = std::atoi(argv[3]), workers = std::atoi(argv[4]);
    if (count < 1 || count > universe || (pop != 0 && pop != 5) || !workers || shard >= workers)
        return 2;
    std::vector<unsigned> seeds;
    seeds.reserve(batch);
    unsigned hits = 0, eligible = 0, ordinal = 0;
    auto start = std::chrono::steady_clock::now();
    // For five-cell searches visit only the binomial subset, skipping empty regions
    // of the seed space. Split eligible seeds evenly over both Cortex-A9 processes.
    for (unsigned seed = pop ? 31 : 1; seed < count;) {
        if (ordinal++ % workers == shard) {
            seeds.push_back(seed);
            ++eligible;
            if (seeds.size() == batch) {
                hits += evaluate(seeds);
                seeds.clear();
            }
        }
        if (pop) {
            unsigned low = seed & -seed, next = seed + low;
            seed = next | (((next ^ seed) >> 2) / low);
        } else ++seed;
    }
    if (!seeds.empty()) hits += evaluate(seeds);
    double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
    std::printf("{\"eligible\":%u,\"hits\":%u,\"worker_seconds\":%.8f}\n", eligible, hits, sec);
}
