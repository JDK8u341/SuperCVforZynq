// Desktop-only comparison kernel for the measured B3/S23 queries.
#include <cuda_runtime.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <string>

#define CUDA(call) do { cudaError_t status = (call); if (status != cudaSuccess) { \
    std::fprintf(stderr, "%s: %s\n", #call, cudaGetErrorString(status)); std::exit(2); } } while (0)

using U64 = unsigned long long;
__constant__ unsigned binomial[26][6];

// Unrank the k=5 combinations in ascending seed ID order.
__device__ unsigned five_cell_id(unsigned rank) {
    unsigned seed = 0;
    int p = 24;
    #pragma unroll
    for (int k = 5; k >= 1; --k) {
        while (binomial[p][k] > rank) --p;
        rank -= binomial[p][k];
        seed |= 1u << p--;
    }
    return seed;
}

__device__ unsigned next_row(unsigned row, unsigned group) {
    // Horizontal triples include the center. Their parity and carries
    // describe all nine input cells when combined with the adjacent rows.
    unsigned left = row << 1, right = row >> 1;
    unsigned parity = left ^ row ^ right;
    unsigned carry = (left & row) | (right & (left | row));
    int y = threadIdx.x & 15;
    unsigned a = __shfl_sync(group, parity, (y+15)&15, 16);
    unsigned b = __shfl_sync(group, parity, (y+1)&15, 16);
    unsigned c = __shfl_sync(group, carry, (y+15)&15, 16);
    unsigned d = __shfl_sync(group, carry, (y+1)&15, 16);
    unsigned lo = a ^ b ^ parity, lc = (a & b) | (parity & (a | b));
    unsigned hi = c ^ d ^ carry, hc = (c & d) | (carry & (c | d));
    unsigned three = lo & ~hc & (hi ^ lc);
    unsigned four = ~lo & ((hc & ~hi & ~lc) | (~hc & hi & lc));
    return three | (row & four);
}

__device__ unsigned seed_row(unsigned seed, int y) {
    return y >= 5 && y < 10 ? ((seed >> ((y-5)*5)) & 31) << 5 : 0;
}

__device__ void hit(unsigned seed, U64 *out) {
    atomicAdd(out, 1ull);
    atomicAdd(out+1, static_cast<U64>(seed));
}

template<bool sparse, bool supplied_ids=false>
__global__ void four_steps(unsigned total, U64 *out, const unsigned *ids=nullptr) {
    unsigned tid = blockIdx.x * blockDim.x + threadIdx.x;
    int y = threadIdx.x & 15;
    unsigned group = 0xffffu << (threadIdx.x & 16);
    unsigned base = (tid >> 4) * 2;
    if (base >= total) return;
    unsigned rank = base + (y & 1);
    unsigned id = rank < total ? rank : 0;
    if (sparse && y < 2 && rank < total) id = five_cell_id(rank);
    if (supplied_ids && y < 2 && rank < total) id = ids[rank];
    unsigned s0 = __shfl_sync(group, id, 0, 16);
    unsigned s1 = __shfl_sync(group, id, 1, 16);
    unsigned initial = seed_row(s0, y) | (seed_row(s1, y) << 16);
    unsigned row = initial;
    // Four steps can only occupy x,y in [1,13]. The two 16-bit fields
    // never touch and a wraparound shuffle reads an empty outer row.
    #pragma unroll
    for (int t = 0; t < 4; ++t) row = next_row(row, group);
    unsigned want = __shfl_sync(group, initial, (y+15)&15, 16) << 1;
    unsigned diff = row ^ want;
    bool match0 = __all_sync(group, !(diff & 65535));
    bool match1 = __all_sync(group, !(diff >> 16));
    if (y == 0 && s0 && match0) hit(s0, out);
    if (y == 1 && base+1 < total && s1 && match1) hit(s1, out);
}

// A proven fixed point can never have primitive period two. After an exact
// two-cycle is reached, only the parity of the target generation matters.
// Each transpose orbit is described by two ten-bit triangles a>=b plus
// five free diagonal bits. The board boundaries are identical on both axes.
__device__ unsigned triangle_id(unsigned a, unsigned b, unsigned diagonal) {
    unsigned id=0;
    #pragma unroll
    for (int y=0; y<5; ++y) {
        id |= ((diagonal >> y) & 1) << (6*y);
        #pragma unroll
        for (int x=y+1; x<5; ++x) {
            int pos=y*(9-y)/2+x-y-1;
            id |= ((a>>pos)&1) << (5*y+x);
            id |= ((b>>pos)&1) << (5*x+y);
        }
    }
    return id;
}

template<bool transpose_orbits>
__global__ void blinker_at_256(unsigned first, unsigned end, U64 *out) {
    unsigned tid = blockIdx.x * blockDim.x + threadIdx.x;
    unsigned index = first + (tid >> 4);
    if (index >= end) return;
    int y = threadIdx.x & 15;
    unsigned group = 0xffffu << (threadIdx.x & 16);
    unsigned seed=index, partner=index;
    if (transpose_orbits) {
        if (y==0) {
            unsigned rank=index>>5, diagonal=index&31;
            unsigned a=static_cast<unsigned>((sqrtf(8.0f*rank+1.0f)-1.0f)*0.5f);
            if (a*(a+1)/2>rank) --a;
            if ((a+1)*(a+2)/2<=rank) ++a;
            unsigned b=rank-a*(a+1)/2;
            seed=triangle_id(a,b,diagonal);
            partner=triangle_id(b,a,diagonal);
        }
        seed=__shfl_sync(group,seed,0,16);
    }
    unsigned row = seed_row(seed, y), prev = 0;
    for (int gen = 1; gen <= 258; ++gen) {
        unsigned next = next_row(row, group) & 65535;
        unsigned edge = (y == 0 || y == 15) ? next : (next & 0x8001);
        if (__any_sync(group, edge) || __all_sync(group, next == row)) return;
        if (gen >= 2 && __all_sync(group, next == prev)) {
            unsigned pop = __popc((gen & 1) ? row : next);
            #pragma unroll
            for (int step = 8; step; step >>= 1)
                pop += __shfl_xor_sync(group, pop, step, 16);
            if (!y && pop == 3) {
                if (transpose_orbits && partner!=seed) {
                    atomicAdd(out,2ull);
                    atomicAdd(out+1,static_cast<U64>(seed)+partner);
                } else hit(seed, out);
            }
            return;
        }
        prev = row;
        row = next;
    }
}

#include "d4.cuh"

#ifndef LIFE_CUDA_KERNELS_ONLY
int main(int argc, char **argv) {
    if (argc != 5) return 2;
    unsigned count = std::stoul(argv[1]);
    int mode = std::stoi(argv[2]);
    if (count == 0 || count > (1u<<25) || (mode != 0 && mode != 5 && mode != 256)
        || std::stoi(argv[3]) != 0 || std::stoi(argv[4]) != 1) return 2;
    bool symmetry = std::getenv("LIFE_CUDA_TRANSPOSE") != nullptr;
    bool d4 = std::getenv("LIFE_CUDA_D4") != nullptr;
    if ((symmetry && d4) || ((symmetry || d4) && (mode!=256 || count!=(1u<<25)))) return 2;
    unsigned choose[26][6] = {};
    for (int n = 0; n <= 25; ++n) {
        choose[n][0] = 1;
        for (int k = 1; n && k <= 5; ++k)
            choose[n][k] = choose[n-1][k-1] + choose[n-1][k];
    }
    unsigned total = count;
    if (mode == 5) {
        total = 0;
        int left = 5;
        for (int p = 25; p >= 0; --p) if (count & (1u<<p)) {
            total += choose[p][left];
            if (--left < 0) break;
        }
    }
    if (symmetry) total=32*1024*1025/2;
    if (d4) total=43*(1u<<17);
    CUDA(cudaSetDevice(0));
    if (d4) CUDA(load_d4_geometry());
    CUDA(cudaMemcpyToSymbol(binomial, choose, sizeof choose));
    U64 *device_result;
    CUDA(cudaMalloc(&device_result, 2*sizeof(U64)));
    auto run = [&] {
        std::array<U64,2> result{};
        auto start = std::chrono::steady_clock::now();
        CUDA(cudaMemset(device_result, 0, 2*sizeof(U64)));
        unsigned groups = mode == 256 ? total : (total+1)/2;
        // Chunk long jobs so display-attached Windows GPUs remain responsive.
        if (groups) {
            unsigned blocks = (groups+15)/16;
            if (mode == 0) four_steps<false><<<blocks,256>>>(total,device_result);
            if (mode == 5) four_steps<true><<<blocks,256>>>(total,device_result);
            if (mode == 256) {
                constexpr unsigned chunk = 1u << 17;
                for (unsigned first = 0; first < total; first += chunk) {
                    unsigned end = std::min(total, first + chunk);
                    if (d4)
                        blinker_d4<<<(end-first+15)/16,256>>>(first,end,device_result);
                    else if (symmetry)
                        blinker_at_256<true><<<(end-first+15)/16,256>>>(first,end,device_result);
                    else
                        blinker_at_256<false><<<(end-first+15)/16,256>>>(first,end,device_result);
                }
            }
            CUDA(cudaGetLastError());
        }
        CUDA(cudaMemcpy(result.data(), device_result, 2*sizeof(U64), cudaMemcpyDeviceToHost));
        double elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
        unsigned eligible = mode == 0 ? total-1 : ((symmetry||d4) ? count : total);
        std::printf("{\"eligible\":%u,\"hits\":%llu,\"sum_ids\":%llu,\"worker_seconds\":%.9f}\n",
                    eligible,result[0],result[1],elapsed);
        std::fflush(stdout);
    };
    if (std::getenv("LIFE_BENCH_PERSIST")) {
        std::cout << "READY" << std::endl;
        std::string line;
        while (std::getline(std::cin, line)) {
            if (line != "GO") return 2;
            run();
        }
    } else run();
    CUDA(cudaFree(device_result));
}
#endif
