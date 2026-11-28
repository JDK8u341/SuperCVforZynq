// Benchmarks bounded oscillator queries, with the identical search on host and device.
// Build as C++ for a native CPU, or with nvcc for CUDA. Outputs sorted by the caller.
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>
#ifdef __CUDACC__
#include <cuda_runtime.h>
#define BOTH __host__ __device__
#define CHECK(call)                                                                                    \
    do {                                                                                               \
        cudaError_t e = (call);                                                                        \
        if (e != cudaSuccess) {                                                                        \
            std::fprintf(stderr, "%s\n", cudaGetErrorString(e));                                       \
            std::exit(2);                                                                              \
        }                                                                                              \
    } while (0)
#else
#define BOTH
#endif
using ID = uint64_t;
struct Query {
    int w, h, p, stator, free_count;
    unsigned rows[16], free_pos[16];
};
struct Node {
    unsigned upper, middle;
    ID a, b;
};
constexpr unsigned capacity = 1u << 20;
static_assert(sizeof(ID) == 8, "64-bit IDs required");

BOTH unsigned bits3(unsigned triple, int phase) {
    unsigned a = triple >> phase;
    return (a & 1) | ((a >> 1) & 2) | ((a >> 2) & 4);
}
BOTH int pop3(unsigned x) { return (x & 1) + ((x >> 1) & 1) + ((x >> 2) & 1); }
BOTH bool rule(int n, unsigned middle) { return n == 3 || (n == 2 && (middle & 2)); }
struct Rules {
    unsigned char choices[64 * 64 * 16];
};
void build(Rules &tab) {
    for (unsigned up = 0; up < 64; ++up)
        for (unsigned mid = 0; mid < 64; ++mid)
            for (unsigned partial = 0; partial < 16; ++partial) {
                unsigned choices = 0;
                for (unsigned v = 0; v < 4; ++v) {
                    bool ok = true;
                    for (int p = 0; p < 2; ++p) {
                        unsigned a = bits3(up, p), b = bits3(mid, p), c = bits3(partial | (v << 4), p);
                        if (rule(pop3(a) + pop3(b & 5) + pop3(c), b) != bool(bits3(mid, 1 - p) & 2))
                            ok = false;
                    }
                    choices |= unsigned(ok) << v;
                }
                tab.choices[(up * 64 + mid) * 16 + partial] = choices;
            }
}
BOTH unsigned reserve(unsigned *n) {
#ifdef __CUDA_ARCH__
    return atomicAdd(n, 1u);
#else
    return (*n)++;
#endif
}
BOTH void record(ID id, ID *ids, unsigned *n) {
    unsigned i = reserve(n);
    if (i < capacity)
        ids[i] = id;
}
// One frontier task generates the allowed next row, verifying both phase transitions
// at x-1 as soon as its bottom-right neighbour is known. Two zero symbols flush the rim.
BOTH void expand(const Query &q, const Rules *tab, const Node &node, int y, Node *out, ID *ids,
                 unsigned *n) {
    unsigned masks[12], prefix[12] = {}, ra[12] = {}, rb[12] = {};
    int x = 0;
    bool enter = true;
    while (x >= 0) {
        if (enter) {
            unsigned up = ((node.upper << 4) >> (2 * x)) & 63,
                     mid = ((node.middle << 4) >> (2 * x)) & 63;
            unsigned tail =
                x >= 2 ? (prefix[x] >> (2 * (x - 2))) & 15 : (prefix[x] << (2 * (2 - x))) & 15;
            unsigned opts = tab->choices[(up * 64 + mid) * 16 + tail];
            if (y == q.h || x >= q.w)
                opts &= 1;
            else if (q.p == 1)
                opts &= 9;
            else if (q.stator) {
                opts &= 7;
                if (!(node.a || ra[x]))
                    opts &= ~4u;
            }
            masks[x] = opts;
        }
        if (!masks[x]) {
            --x;
            enter = false;
            continue;
        }
        unsigned opt = masks[x] & -masks[x];
        masks[x] ^= opt;
        int v = opt == 1 ? 0 : opt == 2 ? 1 : opt == 4 ? 2 : 3;
        if (x == q.w + 1) {
            if (y == q.h) {
                // The row *below* the final forced-zero row must stay dead as well.
                unsigned last = node.middle;
                if (last & (last >> 2) & (last >> 4)) {
                    enter = false;
                    continue;
                }
                if (node.a && (q.p == 1 || node.a != node.b)) {
                    record(node.a, ids, n);
                    if (q.stator)
                        record(node.b, ids, n);
                }
            } else {
                unsigned i = reserve(n);
                if (i < capacity)
                    out[i] = {node.middle, prefix[x], node.a | (ID(ra[x]) << (y * q.w)),
                              node.b | (ID(rb[x]) << (y * q.w))};
            }
            enter = false;
            continue;
        }
        prefix[x + 1] = prefix[x] | (unsigned(v) << (2 * x));
        ra[x + 1] = ra[x] | ((v & 1u) << x);
        rb[x + 1] = rb[x] | ((unsigned(v) >> 1) << x);
        ++x;
        enter = true;
    }
}
// Bit-sliced B3/S23 counts across a row. Bit zero and bit w+1 are the outside halo.
BOTH unsigned nextrow(unsigned a, unsigned b, unsigned c) {
    unsigned lo = 0, two = 0, four = 0, eight = 0;
    unsigned ns[8] = {a << 1, a, a >> 1, b << 1, b >> 1, c << 1, c, c >> 1};
    for (int k = 0; k < 8; ++k) {
        unsigned c1 = lo & ns[k], c2 = two & c1, c3 = four & c2;
        lo ^= ns[k];
        two ^= c1;
        four ^= c2;
        eight |= c3;
    }
    return ~eight & ~four & two & (lo | b);
}
BOTH void pinned(const Query &q, unsigned ordinal, ID *ids, unsigned *n) {
    unsigned seed[18] = {}, cur[18] = {}, next[18] = {}, common[18] = {};
    unsigned id = ordinal ^ (ordinal >> 1);
    for (int y = 1; y <= q.h; ++y)
        seed[y] = q.rows[y - 1] << 1;
    for (int k = 0; k < q.free_count; ++k)
        if (id & (1u << k)) {
            unsigned pos = q.free_pos[k];
            seed[pos / q.w + 1] |= 2u << (pos % q.w);
        }
    unsigned any = 0, inside = (2u << q.w) - 2;
    for (int y = 1; y <= q.h; ++y) {
        any |= seed[y];
        common[y] = cur[y] = seed[y];
    }
    if (!any)
        return;
    for (int t = 1; t <= q.p; ++t) {
        if (nextrow(0, 0, cur[1]) || nextrow(cur[q.h], 0, 0))
            return;
        unsigned difference = 0, stator = 0;
        for (int y = 1; y <= q.h; ++y) {
            next[y] = nextrow(cur[y - 1], cur[y], cur[y + 1]);
            if (next[y] & ~inside)
                return;
            difference |= next[y] ^ seed[y];
            stator |= (common[y] &= next[y]);
        }
        if (!difference) {
            if (t == q.p && (!q.stator || !stator))
                record(id, ids, n);
            return;
        }
        for (int y = 1; y <= q.h; ++y)
            cur[y] = next[y];
    }
}
#ifdef __CUDACC__
__global__ void row_kernel(Query q, const Rules *r, const Node *in, unsigned count, int y, Node *out,
                           ID *ids, unsigned *n) {
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < count)
        expand(q, r, in[i], y, out, ids, n);
}
__global__ void seed_kernel(Query q, unsigned total, ID *ids, unsigned *n) {
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < total)
        pinned(q, i, ids, n);
}
#endif
#include "exact_counts.cuh"
int main() {
    Rules rules;
    build(rules);
    Node root = {};
    std::vector<ID> hits;
#ifdef __CUDACC__
    Node *first, *second;
    ID *ids;
    Rules *table;
    unsigned *counter;
    CHECK(cudaMalloc(&first, capacity * sizeof(Node)));
    CHECK(cudaMalloc(&second, capacity * sizeof(Node)));
    CHECK(cudaMalloc(&ids, capacity * sizeof(ID)));
    CHECK(cudaMalloc(&counter, sizeof(unsigned)));
    CHECK(cudaMalloc(&table, sizeof(Rules)));
    CHECK(cudaMemcpy(table, &rules, sizeof(Rules), cudaMemcpyHostToDevice));
#else
    std::vector<Node> host_first(capacity), host_second(capacity);
    std::vector<ID> storage(capacity);
    Node *first = host_first.data(), *second = host_second.data();
    ID *ids = storage.data();
#endif
    CountBuffers counts;
    puts("READY");
    fflush(stdout);
    Query q = {};
    while (scanf("%d%d%d%d%d", &q.w, &q.h, &q.p, &q.stator, &q.free_count) == 5) {
        bool fixed = q.free_count >= 0;
        if (q.w < 1 || q.h < 1 || q.p < 1 || q.p > 64 || q.h > 16 || q.w > 28 || q.free_count > 16 ||
            (!fixed && (q.w > 8 || q.h * q.w > 64 || q.p > 2)))
            return 2;
        if (q.free_count == -2) {
            // These bounded counts (including prefix multiplicities) fit uint64_t.
            if (q.stator || (q.p == 2 && (q.w > 5 || q.h > 10)) || (q.p == 1 && (q.w > 8 || q.h > 8)))
                return 2;
#ifndef __CUDACC__
            Rules *table = &rules;
            unsigned *counter = nullptr;
#endif
            Count still = counts.search(q.w, q.h, true, table, counter);
            Count result =
                q.p == 1 ? still - 1 : counts.search(q.w, q.h, false, table, counter) - still;
            printf("COUNT %llu\n", result);
            fflush(stdout);
            continue;
        }
        if (fixed) {
            for (int y = 0; y < q.h; ++y)
                if (scanf("%u", &q.rows[y]) != 1 || q.rows[y] >= (1u << q.w))
                    return 2;
            for (int k = 0; k < q.free_count; ++k)
                if (scanf("%u", &q.free_pos[k]) != 1 || q.free_pos[k] >= unsigned(q.w * q.h))
                    return 2;
        }
        unsigned peak = 1;
        unsigned count = 1;
        if (!fixed) {
#ifdef __CUDACC__
            CHECK(cudaMemcpy(first, &root, sizeof(root), cudaMemcpyHostToDevice));
#else
            first[0] = root;
#endif
        }
        for (int y = 0; count && y <= (fixed ? 0 : q.h); ++y) {
            unsigned n = 0;
#ifdef __CUDACC__
            CHECK(cudaMemset(counter, 0, sizeof(unsigned)));
            if (fixed) {
                unsigned t = 1u << q.free_count;
                seed_kernel<<<(t + 127) / 128, 128>>>(q, t, ids, counter);
            } else
                row_kernel<<<(count + 127) / 128, 128>>>(q, table, first, count, y, second, ids,
                                                         counter);
            CHECK(cudaGetLastError());
            CHECK(cudaMemcpy(&n, counter, sizeof(n), cudaMemcpyDeviceToHost));
#else
            if (fixed)
                for (unsigned i = 0; i < (1u << q.free_count); ++i)
                    pinned(q, i, ids, &n);
            else
                for (unsigned i = 0; i < count; ++i)
                    expand(q, &rules, first[i], y, second, ids, &n);
#endif
            if (n > capacity) {
                std::fprintf(stderr, "frontier overflow row %d: %u\n", y, n);
                return 3;
            }
            peak = std::max(peak, n);
            count = n;
            std::swap(first, second);
        }
        hits.resize(count);
#ifdef __CUDACC__
        if (count)
            CHECK(cudaMemcpy(hits.data(), ids, count * sizeof(ID), cudaMemcpyDeviceToHost));
#else
        if (count)
            std::copy_n(ids, count, hits.data());
#endif
        printf("%u %u", unsigned(hits.size()), peak);
        for (ID id : hits)
            printf(" %llu", (unsigned long long)id);
        puts("");
        fflush(stdout);
    }
    return ferror(stdin) ? 2 : 0;
}
