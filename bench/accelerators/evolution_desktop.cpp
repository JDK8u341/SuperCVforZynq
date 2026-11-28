// Drive upstream one-generation kernels on bounded recovery and multitime queries.
// The complete causal cone fits the simulated grid. Count every distinct seed.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#if defined(USE_LIFELIB)
#include "avxlife/lifelogic/iterators_b3s23.h"
#elif defined(USE_LIFEALG)
#include "avx23.cpp"
void registerAlgo(const char *, lifealgofactory *) {}
#else
#include "hlifealgo.h"
#include "qlifealgo.h"
#endif
using Grid = std::vector<unsigned char>;
using Mask = std::vector<int>;
struct Query {
    int w, h, t, period, box, x0, y0, x1, y1;
    Mask fixed, free;
};
struct Check {
    int time, lo, hi, dx, dy, shift;
    Mask on, off;
};
struct Stepper {
    int w, h;
#ifdef USE_LIFEALG
    avx23algo world;
#endif
    explicit Stepper(int width, int height) : w(width), h(height) {
#ifdef USE_LIFEALG
        world.init(256, h + 4);
        free(world.u0);
        free(world.u1);
        size_t n = sizeof(lifeword) * (h + 5);
        world.u0 = (lifeword *)aligned_alloc(32, n);
        world.u1 = (lifeword *)aligned_alloc(32, n);
        if (!world.u0 || !world.u1)
            std::abort();
#endif
    }
    ~Stepper() {
#ifdef USE_LIFEALG
        free(world.u0);
        free(world.u1);
#endif
    }
    void step(const Grid &cur, Grid &next) {
#ifdef USE_LIFELIB
        for (int top = 0; top < h; top += 28)
            for (int left = 0; left < w; left += 28) {
                alignas(64) uint32_t bits[32] = {}, scratch[32];
                for (int y = std::max(0, top - 2); y < std::min(h, top + 30); ++y)
                    for (int x = std::max(0, left - 2); x < std::min(w, left + 30); ++x)
                        bits[y - top + 2] |= uint32_t(cur[y * w + x]) << (x - left + 2);
                b3s23::iterate_avx512_32_28(bits, scratch, nullptr, nullptr, nullptr, true);
                for (int y = top; y < std::min(h, top + 28); ++y)
                    for (int x = left; x < std::min(w, left + 28); ++x)
                        next[y * w + x] = (bits[y - top + 2] >> (x - left + 2)) & 1;
            }
#elif defined(USE_LIFEALG)
        uint64_t *buf = (uint64_t *)world.u0;
        std::memset(world.u0, 0, 32 * (h + 4));
        std::memset(world.u1, 0, 32 * (h + 4));
        for (int y = 0; y < h; ++y)
            for (int x = 0; x < w; ++x)
                if (cur[y * w + x])
                    buf[(y + 2) * 4 + (x + 2) / 64] |= uint64_t(1) << ((x + 2) % 64);
        world.nextstep(0, 1, 0);
        world.swap();
        buf = (uint64_t *)world.u0;
        for (int y = 0; y < h; ++y)
            for (int x = 0; x < w; ++x)
                next[y * w + x] = (buf[(y + 2) * 4 + (x + 2) / 64] >> ((x + 2) % 64)) & 1;
#endif
    }
};
struct Upstream {
    Stepper engine;
    const char *name;
    Upstream(const Query &q, const char *n) : engine(q.w, q.h), name(n) {}
    template <class W> bool run(const Query &q, const std::vector<Check> &checks, unsigned id) {
        Grid seed(q.w * q.h), next(seed), perm;
        for (int j : q.fixed)
            seed[j] = 1;
        for (unsigned i = 0; i < q.free.size(); ++i)
            if (id & (1u << i))
                seed[q.free[i]] = 1;
        Grid cur = seed;
        perm = seed;
#if !defined(USE_LIFELIB) && !defined(USE_LIFEALG)
        W world;
        if (world.setrule("B3/S23"))
            std::abort();
        for (int y = 0; y < q.h; ++y)
            for (int x = 0; x < q.w; ++x)
                if (cur[y * q.w + x])
                    world.setcell(x, y, 1);
        world.endofpattern();
        world.setIncrement(1);
#endif
        for (int t = 0; t <= q.t; ++t) {
            for (const auto &c : checks)
                if (c.time == t) {
                    if (c.lo || c.hi < q.w * q.h) {
                        int pop = std::count(cur.begin(), cur.end(), 1);
                        if (pop < c.lo || pop > c.hi)
                            return false;
                    }
                    for (int p : c.on)
                        if (!cur[p])
                            return false;
                    for (int p : c.off)
                        if (cur[p])
                            return false;
                    if (c.shift) {
                        for (int y = 0; y < q.h; ++y)
                            for (int x = 0; x < q.w; ++x) {
                                int xx = x - c.dx, yy = y - c.dy;
                                bool expected =
                                    xx >= 0 && xx < q.w && yy >= 0 && yy < q.h && seed[yy * q.w + xx];
                                if (cur[y * q.w + x] != expected)
                                    return false;
                            }
                    }
                }
            if (q.box && t) {
                for (int y = 0; y < q.h; ++y)
                    for (int x = 0; x < q.w; ++x)
                        if (cur[y * q.w + x] && (x < q.x0 || x >= q.x1 || y < q.y0 || y >= q.y1))
                            return false;
                if ((cur == seed) != (t == q.period))
                    return false;
                for (size_t i = 0; i < perm.size(); ++i)
                    perm[i] &= cur[i];
                if (t == q.period && std::find(perm.begin(), perm.end(), 1) != perm.end())
                    return false;
            }
            if (t == q.t)
                break;
#if !defined(USE_LIFELIB) && !defined(USE_LIFEALG)
            world.step();
            for (int y = 0; y < q.h; ++y)
                for (int x = 0; x < q.w; ++x)
                    next[y * q.w + x] = world.getcell(x, y);
#else
            engine.step(cur, next);
#endif
            cur.swap(next);
        }
        return true;
    }
};
int number() {
    int n;
    if (scanf("%d", &n) != 1)
        std::exit(2);
    return n;
}
Mask positions() {
    int n = number();
    if (n < 0)
        std::exit(2);
    Mask a(n);
    for (int &x : a)
        x = number();
    return a;
}
int main(int argc, char **argv) {
    if (argc != 2)
        return 2;
    puts("READY");
    fflush(stdout);
    int w;
    while (scanf("%d", &w) == 1) {
        Query q = {};
        q.w = w;
        q.h = number();
        q.t = number();
        q.period = number();
        q.box = number();
        q.x0 = number();
        q.y0 = number();
        q.x1 = number();
        q.y1 = number();
        q.fixed = positions();
        q.free = positions();
        int nc = number();
        if (w < 1 || w > 248 || q.h < 1 || q.free.size() > 16 || nc < 0)
            return 2;
        std::vector<Check> checks(nc);
        for (Check &c : checks) {
            c.time = number();
            c.lo = number();
            c.hi = number();
            c.dx = number();
            c.dy = number();
            c.shift = number();
            c.on = positions();
            c.off = positions();
        }
        Upstream s(q, argv[1]);
        std::vector<unsigned> result;
        for (unsigned id = 0; id < (1u << q.free.size()); ++id) {
#if defined(USE_LIFELIB) || defined(USE_LIFEALG)
            bool hit = s.run<int>(q, checks, id);
#else
            bool hit = std::string(argv[1]) == "quicklife" ? s.run<qlifealgo>(q, checks, id)
                                                           : s.run<hlifealgo>(q, checks, id);
#endif
            if (hit)
                result.push_back(id);
        }
        printf("%u", unsigned(result.size()));
        for (unsigned i : result)
            printf(" %u", i);
        puts("");
        fflush(stdout);
    }
}
