// Same 76 canonical eight-cell prefixes as the FPGA/CUDA P4 domain.
// Build once per upstream engine; reuse the original adapters' four-step kernels.
#define main original_cli_main
#if defined(USE_LIFELIB)
#include "../desktop/lifelib/search.cpp"
#elif defined(USE_LIFEALG)
#include "../desktop/lifealg/scan.cpp"
#else
#include "../desktop/golly/search.cpp"
#endif
#undef main
#include <array>
#include <iostream>
#include <string>
#include <vector>
#include <algorithm>
#include <chrono>
#include <cstring>

namespace matched {
struct Group {
    unsigned fixed, directions, first, len;
};
struct Domain {
    std::vector<unsigned> residual[6];
    std::vector<Group> groups;
    unsigned total = 0, height;
    explicit Domain(bool five) : height(five ? 5 : 4) {
        unsigned free = 5 * height - 8;
        for (unsigned r = 0; r < (1u << free); ++r) {
            unsigned k = __builtin_popcount(r);
            if (five && k > 5)
                continue;
            unsigned seed = ((r & 1) << 2) | ((r & ((1u << (free - 1)) - 2)) << 4) |
                            ((r >> (free - 1)) << (5 * height - 3));
            residual[five ? k : 0].push_back(seed);
        }
        for (unsigned p = 0; p < 256; ++p) {
            unsigned top = p & 15, bottom = p >> 4;
            auto rev = [](unsigned x) {
                return ((x & 1) << 3) | ((x & 2) << 1) | ((x & 4) >> 1) | (x >> 3);
            };
            unsigned images[4] = {p, rev(top) + 16 * rev(bottom), bottom + 16 * top,
                                  rev(bottom) + 16 * rev(top)};
            if (*std::min_element(images, images + 4) != p)
                continue;
            unsigned k = __builtin_popcount(p);
            if (five && k > 5)
                continue;
            unsigned dirs = 0;
            for (int d = 0; d < 4; ++d)
                if (std::find(images, images + d, images[d]) == images + d)
                    dirs |= 1u << d;
            auto spread = [](unsigned x) { return (x & 3) | ((x & 12) << 1); };
            unsigned fixed = spread(top) | (spread(bottom) << (5 * (height - 1)));
            unsigned len = unsigned(residual[five ? 5 - k : 0].size());
            groups.push_back({fixed, dirs, total, len});
            total += len;
        }
    }
};
unsigned reflect(unsigned seed, unsigned d, unsigned h) {
    unsigned id = 0;
    for (unsigned y = 0; y < h; ++y)
        for (unsigned x = 0; x < 5; ++x)
            if (seed & (1u << (5 * y + x)))
                id |= 1u << (5 * ((d & 2) ? h - 1 - y : y) + ((d & 1) ? 4 - x : x));
    return id;
}
#ifndef USE_LIFEALG
#ifndef USE_LIFELIB
template <class W> void golly_four(const unsigned *s, unsigned size, unsigned *masks) {
    W world;
    if (world.setrule("B3/S23"))
        std::abort();
    for (unsigned i = 0; i < size; ++i)
        for (unsigned a = s[i]; a; a &= a - 1) {
            unsigned b = __builtin_ctz(a);
            world.setcell(16 * (i % 32) + 5 + b % 5, 16 * (i / 32) + 5 + b / 5, 1);
        }
    world.endofpattern();
    world.setIncrement(4);
    world.step();
    for (unsigned i = 0; i < size; ++i) {
        if (!s[i])
            continue;
        int left = 16 * (i % 32), top = 16 * (i / 32);
        for (unsigned d = 0; d < 4; ++d) {
            unsigned a = s[i];
            for (; a; a &= a - 1) {
                unsigned b = __builtin_ctz(a);
                if (!world.getcell(left + ((d & 1) ? 4 : 6) + b % 5, top + ((d & 2) ? 4 : 6) + b / 5))
                    break;
            }
            if (a)
                continue;
            unsigned pop = 0;
            for (int y = 1; y <= 13; ++y)
                for (int x = 1; x <= 13; ++x)
                    pop += world.getcell(left + x, top + y);
            if (pop == unsigned(__builtin_popcount(s[i])))
                masks[i] |= 1u << d;
        }
    }
}
#endif
#endif
void run(const Domain &domain, unsigned pop, unsigned shard, unsigned workers, const char *engine) {
    auto begin = std::chrono::steady_clock::now();
#if defined(USE_LIFELIB)
    constexpr unsigned size = 4;
#elif defined(USE_LIFEALG)
    constexpr unsigned size = batch;
    Engine sim;
#else
    constexpr unsigned size = 1024;
#endif
    std::array<unsigned, size> seeds = {}, directions = {};
    unsigned filled = 0, hits = 0, reps = 0, eligible = 0;
    uint64_t sum = 0;
    auto flush = [&]() {
        std::array<unsigned, size> masks = {};
#if defined(USE_LIFELIB)
        unsigned dmask[4];
        matches(seeds, dmask);
        for (unsigned i = 0; i < filled; ++i)
            for (unsigned d = 0; d < 4; ++d)
                if (dmask[d] & (1u << i))
                    masks[i] |= 1u << d;
#elif defined(USE_LIFEALG)
        Result scratch;
        sim.evaluate(seeds, filled, scratch, masks.data());
#else
        if (!strcmp(engine, "quicklife"))
            golly_four<qlifealgo>(seeds.data(), filled, masks.data());
        else
            golly_four<hlifealgo>(seeds.data(), filled, masks.data());
#endif
        for (unsigned i = 0; i < filled; ++i) {
            if (!seeds[i])
                continue;
            unsigned m = masks[i] & directions[i];
            for (; m; m &= m - 1) {
                ++hits;
                sum += reflect(seeds[i], __builtin_ctz(m), domain.height);
            }
        }
        filled = 0;
    };
    unsigned first = uint64_t(domain.total) * shard / workers,
             last = uint64_t(domain.total) * (shard + 1) / workers;
    for (const auto &g : domain.groups) {
        unsigned start = std::max(first, g.first), end = std::min(last, g.first + g.len);
        const auto &residual = domain.residual[pop ? 5 - __builtin_popcount(g.fixed) : 0];
        for (unsigned j = start; j < end; ++j) {
            unsigned seed = g.fixed | residual[j - g.first];
            eligible += seed ? __builtin_popcount(g.directions) : 0;
            ++reps;
            seeds[filled] = seed;
            directions[filled++] = g.directions;
            if (filled == size)
                flush();
        }
    }
    if (filled)
        flush();
    double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count();
    std::cout << "{\"eligible\":" << eligible << ",\"hits\":" << hits << ",\"sum_ids\":" << sum
              << ",\"representatives\":" << reps << ",\"worker_seconds\":" << seconds << "}"
              << std::endl;
}
} // namespace matched
int main(int argc, char **argv) {
    const char *engine = "simd";
    if (argc == 6) {
        engine = argv[1];
        ++argv;
        --argc;
    }
    if (argc != 5)
        return 2;
    unsigned limit = std::strtoul(argv[1], nullptr, 10), pop = std::strtoul(argv[2], nullptr, 10);
    unsigned shard = std::strtoul(argv[3], nullptr, 10), workers = std::strtoul(argv[4], nullptr, 10);
    if (!((pop == 5 && limit == (1u << 25)) || (!pop && limit == (1u << 20))) || !workers ||
        shard >= workers)
        return 2;
    matched::Domain domain(pop == 5);
    if (domain.total != (pop ? 20040 : 311296))
        return 3;
    std::cout << "READY" << std::endl;
    std::string command;
    while (std::getline(std::cin, command)) {
        if (command != "GO")
            return 2;
        matched::run(domain, pop, shard, workers, engine);
    }
}
