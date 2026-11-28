// Desktop adapter for the unmodified Golly QuickLife and HashLife engines.
#include "hlifealgo.h"
#include "qlifealgo.h"

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
constexpr unsigned universe = 1u << 25;
constexpr unsigned columns = 32, pitch = 16;
unsigned choose[26][6] = {};

struct Result {
    unsigned hits = 0, evolved = 0, xor_ids = 0;
    std::uint64_t sum_ids = 0;
};

void init_combinations() {
    for (unsigned n = 0; n <= 25; ++n) {
        choose[n][0] = 1;
        for (unsigned k = 1; k <= std::min(5u, n); ++k)
            choose[n][k] = choose[n - 1][k - 1] + choose[n - 1][k];
    }
}

// Five-set-bit masks below the exclusive limit, in numeric order.
unsigned count_fives(unsigned limit) {
    if (limit == universe) return choose[25][5];
    unsigned count = 0, left = 5;
    for (int b = 24; b >= 0; --b) {
        if (limit & (1u << b)) {
            count += choose[b][left];
            if (left == 0) break;
            --left;
        }
    }
    return count;
}

unsigned unrank_five(unsigned rank) {
    unsigned mask = 0, left = 5;
    for (int b = 24; b >= 0 && left; --b) {
        if (rank >= choose[b][left]) {
            rank -= choose[b][left--];
            mask |= 1u << b;
        }
    }
    return mask;
}

unsigned next_five(unsigned seed) {
    const unsigned low = seed & -seed, next = seed + low;
    return next | (((next ^ seed) >> 2) / low);
}

template<class World>
void evaluate(const std::vector<unsigned>& seeds, Result& result) {
    // At generation four every descendant lies inside [1,13]^2 of its own
    // 16-cell pitch. This permits one unbounded Golly world per independent batch.
    World world;
    if (world.setrule("B3/S23")) throw std::runtime_error("Golly rejected B3/S23");
    for (unsigned i = 0; i < seeds.size(); ++i) {
        const int x = pitch * (i % columns) + 5, y = pitch * (i / columns) + 5;
        for (unsigned bits = seeds[i]; bits; bits &= bits - 1) {
            const unsigned cell = __builtin_ctz(bits);
            world.setcell(x + cell % 5, y + cell / 5, 1);
        }
    }
    world.endofpattern();
    world.setIncrement(4);
    world.step();
    for (unsigned i = 0; i < seeds.size(); ++i) {
        const int x = pitch * (i % columns), y = pitch * (i / columns);
        const unsigned seed = seeds[i];
        unsigned bits = seed;
        while (bits) {
            const unsigned cell = __builtin_ctz(bits);
            if (!world.getcell(x + 6 + cell % 5, y + 6 + cell / 5)) break;
            bits &= bits - 1;
        }
        if (bits) continue;
        // Verify the whole descendant support, including births outside 5x5.
        unsigned pop = 0;
        for (int dy = 1; dy <= 13; ++dy)
            for (int dx = 1; dx <= 13; ++dx) pop += world.getcell(x + dx, y + dy);
        if (pop == static_cast<unsigned>(__builtin_popcount(seed))) {
            ++result.hits;
            result.sum_ids += seed;
            result.xor_ids ^= seed;
        }
    }
    result.evolved += seeds.size();
}

struct Job {
    std::string engine;
    unsigned limit, population, shard, workers, batch;
};

void run(const Job& job) {
    const auto start = std::chrono::steady_clock::now();
    const unsigned eligible = job.population == 5 ? count_fives(job.limit) : job.limit - 1;
    const auto boundary = [&](unsigned shard) -> unsigned {
        return std::uint64_t(eligible) * shard / job.workers;
    };
    const unsigned first = boundary(job.shard), end = boundary(job.shard + 1);
    std::vector<unsigned> seeds;
    seeds.reserve(job.batch);
    Result result;
    if (first < end) {
        unsigned seed = job.population == 5 ? unrank_five(first) : first + 1;
        for (unsigned i = first; i < end; ++i) {
            seeds.push_back(seed);
            if (seeds.size() == job.batch || i + 1 == end) {
                if (job.engine == "quicklife") evaluate<qlifealgo>(seeds, result);
                else evaluate<hlifealgo>(seeds, result);
                seeds.clear();
            }
            seed = job.population == 5 ? next_five(seed) : seed + 1;
        }
    }
    const double elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
    std::cout << "{\"engine\":\"" << job.engine << "\",\"evolved\":" << result.evolved
              << ",\"hits\":" << result.hits << ",\"sum_ids\":" << result.sum_ids
              << ",\"xor_ids\":" << result.xor_ids << ",\"worker_seconds\":" << elapsed << "}" << std::endl;
}

unsigned number(const char* s) {
    unsigned value;
    const char* end = s + std::strlen(s);
    const auto parsed = std::from_chars(s, end, value);
    if (parsed.ec != std::errc() || parsed.ptr != end)
        throw std::invalid_argument("invalid unsigned integer");
    return value;
}
}

int main(int argc, char** argv) {
    try {
        if (argc != 6 && argc != 7)
            throw std::invalid_argument("usage: golly-search quicklife|hashlife COUNT POP SHARD WORKERS [BATCH]");
        const Job job{argv[1], number(argv[2]), number(argv[3]), number(argv[4]),
                      number(argv[5]), argc == 7 ? number(argv[6]) : 1024u};
        if ((job.engine != "quicklife" && job.engine != "hashlife") ||
            !job.limit || job.limit > universe || (job.population != 0 && job.population != 5) ||
            job.shard >= job.workers || !job.batch || job.batch > 2048)
            throw std::invalid_argument("invalid engine, seed range, population, worker shard or batch size");
        init_combinations();
        const char* persistent = std::getenv("LIFE_BENCH_PERSIST");
        if (persistent && std::string(persistent) == "1") {
            std::cout << "READY" << std::endl;
            std::string command;
            while (std::getline(std::cin, command)) {
                if (command != "GO") throw std::invalid_argument("expected GO");
                run(job);
            }
        } else run(job);
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 2;
    }
}
