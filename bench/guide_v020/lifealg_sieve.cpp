// Build with the same pinned lifealg AVX23 sources as bench/desktop/lifealg.
#define main original_cli_main
#include "../desktop/lifealg/scan.cpp"
#undef main
#include <memory>
#include <vector>

#ifdef _WIN32
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C"
#endif

using Engines = std::vector<std::unique_ptr<Engine>>;

EXPORT void* sieve_open(int workers) {
    auto engines = std::make_unique<Engines>();
    for (int i = 0; i < workers; ++i) engines->push_back(std::make_unique<Engine>());
    return engines.release();
}
EXPORT void sieve_close(void* engines) { delete static_cast<Engines*>(engines); }

static Result search(Engine& engine, const unsigned* ids, unsigned size) {
    Result total;
    std::array<unsigned, batch> seeds{};
    for (unsigned first = 0; first < size; first += batch) {
        unsigned n = size - first < batch ? size - first : batch;
        std::memcpy(seeds.data(), ids + first, n * sizeof(unsigned));
        // The empty seed satisfies the translation equality and must be excluded.
        engine.evaluate(seeds, n, total);
        for (unsigned i = 0; i < n; ++i)
            if (!seeds[i]) --total.hits;
    }
    return total;
}

EXPORT void sieve_search(void* handle, const unsigned* ids, unsigned size, uint64_t* output) {
    auto& engines = *static_cast<Engines*>(handle);
    int workers = static_cast<int>(engines.size());
    if (workers == 1) {
        Result r = search(*engines[0], ids, size);
        output[0] = r.hits;
        output[1] = r.sum_ids;
        return;
    }
    uint64_t hits = 0, sum = 0;
    #pragma omp parallel for num_threads(workers) reduction(+:hits,sum) schedule(static)
    for (int i = 0; i < workers; ++i) {
        unsigned first = size*i/workers, last = size*(i+1)/workers;
        Result r = search(*engines[i], ids + first, last - first);
        hits += r.hits;
        sum += r.sum_ids;
    }
    output[0] = hits;
    output[1] = sum;
}
