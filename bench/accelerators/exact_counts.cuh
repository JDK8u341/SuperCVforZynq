// Count periodic row pairs with transfer DP. The state is the last two rows.
// Different prefixes with the same state have the same legal continuations.
using Count = unsigned long long;
struct Frontier {
    Count *ways;
    unsigned *keys;
};
BOTH unsigned spread(unsigned row, int w, bool still) {
    if (!still)
        return row;
    unsigned out = 0;
    for (int x = 0; x < w; ++x)
        if (row & (1u << x))
            out |= 3u << (2 * x);
    return out;
}
BOTH void accumulate(Count *ways, unsigned *keys, unsigned *n, unsigned index, Count value) {
#ifdef __CUDA_ARCH__
    Count old = atomicAdd(ways + index, value);
#else
    Count old = ways[index];
    ways[index] += value;
#endif
    if (!old)
        keys[reserve(n)] = index;
}
BOTH void transfer(int w, int h, bool still, int y, unsigned key, Count value, const Rules *rules,
                   Frontier out, unsigned *n) {
    int bits = w * (still ? 1 : 2);
    unsigned middle = key & ((1u << bits) - 1), upper = spread(key >> bits, w, still) << 4;
    unsigned mid = spread(middle, w, still) << 4;
    unsigned masks[12], tail[12] = {}, rows[12] = {};
    int x = 0;
    bool enter = true;
    while (x >= 0) {
        if (enter) {
            unsigned up3 = (upper >> (2 * x)) & 63, mid3 = (mid >> (2 * x)) & 63;
            unsigned index = (up3 * 64 + mid3) * 16 + tail[x];
            masks[x] = rules->choices[index] & ((x >= w || y == h) ? 1u : (still ? 9u : 15u));
        }
        if (!masks[x]) {
            --x;
            enter = false;
            continue;
        }
        unsigned bit = masks[x] & -masks[x];
        masks[x] ^= bit;
        unsigned v = bit == 1 ? 0 : bit == 2 ? 1 : bit == 4 ? 2 : 3;
        if (x == w + 1) {
            // y=h appends a zero row and checks the last occupied row. A triple
            // in that last row would also give birth in the forced zero row.
            unsigned prev = mid >> 4;
            if (y < h || !(prev & (prev >> 2) & (prev >> 4)))
                accumulate(out.ways, out.keys, n, y == h ? 0 : (middle << bits) | rows[x], value);
            enter = false;
            continue;
        }
        tail[x + 1] = (tail[x] >> 2) | (v << 2);
        rows[x + 1] = rows[x] | ((still ? (v & 1) : v) << (x * (still ? 1 : 2)));
        ++x;
        enter = true;
    }
}
#ifdef __CUDACC__
__global__ void transfer_kernel(int w, int h, bool still, int y, Frontier in, unsigned count,
                                const Rules *rules, Frontier out, unsigned *n) {
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < count) {
        unsigned key = in.keys[i];
        Count value = in.ways[key];
        in.ways[key] = 0;
        transfer(w, h, still, y, key, value, rules, out, n);
    }
}
#endif
struct CountBuffers {
    Frontier a = {}, b = {};
    CountBuffers() {
        for (Frontier *f : {&a, &b}) {
#ifdef __CUDACC__
            CHECK(cudaMalloc(&f->ways, capacity * sizeof(Count)));
            CHECK(cudaMalloc(&f->keys, capacity * sizeof(unsigned)));
            CHECK(cudaMemset(f->ways, 0, capacity * sizeof(Count)));
#else
            f->ways = new Count[capacity]();
            f->keys = new unsigned[capacity];
#endif
        }
    }
    Count search(int w, int h, bool still, const Rules *r, unsigned *counter) {
        unsigned count = 1, zero = 0;
        Count one = 1, answer = 0;
#ifdef __CUDACC__
        CHECK(cudaMemcpy(a.keys, &zero, sizeof(zero), cudaMemcpyHostToDevice));
        CHECK(cudaMemcpy(a.ways, &one, sizeof(one), cudaMemcpyHostToDevice));
#else
        a.keys[0] = 0;
        a.ways[0] = 1;
#endif
        for (int y = 0; y <= h; ++y) {
            unsigned n = 0;
#ifdef __CUDACC__
            CHECK(cudaMemset(counter, 0, sizeof(unsigned)));
            transfer_kernel<<<(count + 127) / 128, 128>>>(w, h, still, y, a, count, r, b, counter);
            CHECK(cudaGetLastError());
            CHECK(cudaMemcpy(&n, counter, sizeof(n), cudaMemcpyDeviceToHost));
#else
            for (unsigned i = 0; i < count; ++i) {
                unsigned key = a.keys[i];
                Count val = a.ways[key];
                a.ways[key] = 0;
                transfer(w, h, still, y, key, val, r, b, &n);
            }
#endif
            count = n;
            std::swap(a, b);
        }
#ifdef __CUDACC__
        CHECK(cudaMemcpy(&answer, a.ways, sizeof(answer), cudaMemcpyDeviceToHost));
        CHECK(cudaMemset(a.ways, 0, sizeof(answer)));
#else
        answer = a.ways[0];
        a.ways[0] = 0;
#endif
        return answer;
    }
};
