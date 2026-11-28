/* Exhaustive bounded Conway B3/S23 search, using a four-state row transducer.
 * All phases live on the infinite dead plane. Build: cc -O3 -std=c99 life_exact.c -o life-exact
 */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define MAX_W 28
#define MAX_H 128
#define MAX_P 64
#define CACHE_SIZE 4096
#define LIST_MAX 48
#define MEMO_SIZE 65536

typedef uint32_t Row;
typedef struct {
    Row upper, middle, target, on, off;
} Key;
typedef struct {
    uint8_t allowed[MAX_W][4], pair[MAX_W], choices[MAX_W];
    int depth;
    Row prefix;
} Generator;
typedef struct {
    Key key;
    Row list[LIST_MAX];
    int valid, count; /* -1 means that this transition is generated lazily. */
} Entry;
typedef struct {
    Generator gen;
    Row list[LIST_MAX];
    int count, cursor;
} Iterator;
typedef struct {
    Row a, b;
    int row, population_key;
    unsigned edges;
} Frontier;
typedef struct {
    Frontier frontier;
    uint64_t count;
} Memo;

static int width, height, period = 1, min_pop = 1, max_pop = MAX_W * MAX_H;
static int tight, connected, symmetry_x, any_period, count_only, statorless, stopped;
static uint64_t limit, max_nodes, nodes, solutions, cache_hits, lookups;
static uint64_t memo_hits;
static int memoize;
static Memo memo[MEMO_SIZE];
static Row mask, board[MAX_P][MAX_H], on[MAX_H], off[MAX_H];
static int min_suffix[MAX_H+1], max_suffix[MAX_H+1];
static uint8_t rule[8][8][2][4];
static Entry cache[CACHE_SIZE];
/* Iterators survive recursive calls even when a child evicts the cache entry. */
static Iterator iterators[MAX_H][MAX_P];

static unsigned pop(Row x) {
#if defined(__GNUC__) || defined(__clang__)
    return (unsigned)__builtin_popcount(x);
#else
    unsigned n = 0;
    while (x) { x &= x - 1; ++n; }
    return n;
#endif
}

static void init_rule(void) {
    for (int a = 0; a < 8; ++a) for (int b = 0; b < 8; ++b)
    for (int target = 0; target < 2; ++target) for (int pair = 0; pair < 4; ++pair)
    for (int next = 0; next < 2; ++next) {
        int neighbors = (int)(pop(a) + pop(b & 5) + pop(pair)) + next;
        int alive = neighbors == 3 || (neighbors == 2 && (b & 2));
        if (alive == target) rule[a][b][target][pair] |= (uint8_t)(1u << next);
    }
}

static void gen_init(Generator *g, const Key *k) {
    /* Bits at i-2 and i-1 are the automaton state. Choose bit i and verify cell i-1.
     * i=0 and i=width+1 include the exterior columns. Backward viability
     * removes every prefix which cannot finish with two dead exterior bits.
     */
    unsigned viable = 15;
    for (int i = width+1; i >= 0; --i) {
        unsigned a = ((k->upper << 2) >> i) & 7;
        unsigned b = ((k->middle << 2) >> i) & 7;
        unsigned want = ((k->target << 1) >> i) & 1;
        unsigned choices = i >= width || ((k->off >> i) & 1) ? 1u :
                           ((k->on >> i) & 1) ? 2u : 3u;
        unsigned predecessor = 0;
        for (unsigned s = 0; s < 4; ++s) {
            unsigned tail = viable >> (s >> 1);
            unsigned ok = rule[a][b][want][s] & choices & ((tail & 1) | ((tail >> 1) & 2));
            if (ok) predecessor |= 1u << s;
            if (i < width) g->allowed[i][s] = (uint8_t)ok;
        }
        viable = predecessor;
    }
    g->depth = 0;
    g->prefix = 0;
    g->pair[0] = 0;
    g->choices[0] = g->allowed[0][0];
}

static int gen_next(Generator *g, Row *out) {
    while (g->depth >= 0) {
        int d = g->depth;
        unsigned choices = g->choices[d];
        if (!choices) { --g->depth; continue; }
        unsigned bit = !(choices & 1);
        g->choices[d] &= (uint8_t)~(1u << bit);
        g->prefix = (g->prefix & ((1u << d) - 1)) | (bit << d);
        if (d + 1 == width) { *out = g->prefix; return 1; }
        unsigned s = (g->pair[d] >> 1) | (bit << 1);
        ++g->depth;
        g->pair[d+1] = (uint8_t)s;
        g->choices[d+1] = g->allowed[d+1][s];
    }
    return 0;
}

static void iter_init(Iterator *it, const Key *k) {
    uint32_t h = k->upper*0x9e3779b1u ^ k->middle*0x85ebca6bu ^
                 k->target*0xc2b2ae35u ^ k->on*0x27d4eb2fu ^ k->off*0x165667b1u;
    Entry *e = &cache[(h ^ (h >> 16)) & (CACHE_SIZE-1)];
    ++lookups;
    it->cursor = 0;
    if (e->valid && e->key.upper == k->upper && e->key.middle == k->middle &&
        e->key.target == k->target && e->key.on == k->on && e->key.off == k->off) {
        ++cache_hits;
    } else {
        e->valid = 1;
        e->key = *k;
        gen_init(&it->gen, k);
        e->count = 0;
        Row r;
        while (gen_next(&it->gen, &r)) {
            if (e->count == LIST_MAX) { e->count = -1; break; }
            e->list[e->count++] = r;
        }
    }
    it->count = e->count;
    if (it->count < 0) gen_init(&it->gen, k);
    else memcpy(it->list, e->list, (size_t)e->count * sizeof(Row));
}

static int iter_next(Iterator *it, Row *out) {
    if (it->count < 0) return gen_next(&it->gen, out);
    if (it->cursor == it->count) return 0;
    *out = it->list[it->cursor++];
    return 1;
}

/* Padded output bit x+1 represents cell x, including both exterior columns. */
static Row evolve(Row a, Row b, Row c) {
    Row ta = (a << 2) ^ a, tc = (c << 2) ^ c;
    Row ones_a = ta ^ (a << 1), ones_c = tc ^ (c << 1), ones_b = (b << 2) ^ b;
    Row twos_a = ((a << 2) & a) | (ta & (a << 1));
    Row twos_c = ((c << 2) & c) | (tc & (c << 1));
    Row twos_b = (b << 2) & b;
    Row odd_ac = ones_a ^ ones_c, ones = odd_ac ^ ones_b;
    Row carry = (ones_a & ones_c) | (odd_ac & ones_b);
    Row odd_twos = twos_a ^ twos_c, twos = odd_twos ^ twos_b;
    Row four = (twos_a & twos_c) | (odd_twos & twos_b) | (twos & carry);
    return ~four & (twos ^ carry) & (ones | (b << 1));
}

static int reverse_equal(Row a) {
    Row reversed = 0, u = a;
    for (int i = 0; i < width; ++i) { reversed = (reversed << 1) | (u & 1); u >>= 1; }
    return a == reversed;
}

static int is_connected(void) {
    Row reached[MAX_H] = {0};
    int seed = 0;
    while (seed < height && !board[0][seed]) ++seed;
    if (seed == height) return 0;
    reached[seed] = board[0][seed] & (0u - board[0][seed]);
    int changed;
    do {
        changed = 0;
        for (int y = 0; y < height; ++y) {
            Row r = reached[y];
            if (y) r |= reached[y-1];
            if (y+1 < height) r |= reached[y+1];
            r = (r | (r << 1) | (r >> 1)) & board[0][y];
            if (reached[y] != r) { reached[y] = r; changed = 1; }
        }
    } while (changed);
    return memcmp(board[0], reached, height * sizeof(Row)) == 0;
}

static void found(int population) {
    if (!population) return;
    if (statorless) for (int y = 0; y < height; ++y) {
        Row common = board[0][y];
        for (int t = 1; t < period; ++t) common &= board[t][y];
        if (common) return;
    }
    if (!any_period) for (int t = 1; t < period; ++t) {
        if (period % t == 0 && !memcmp(board[0], board[t], height*sizeof(Row))) return;
    }
    if (tight) {
        Row edges = 0, top = 0, bottom = 0;
        for (int t = 0; t < period; ++t) {
            top |= board[t][0]; bottom |= board[t][height-1];
            for (int y = 0; y < height; ++y) edges |= board[t][y];
        }
        if (!top || !bottom || !(edges & 1) || !(edges & (1u << (width-1)))) return;
    }
    if (connected && !is_connected()) return;
    if (solutions == UINT64_MAX) { stopped = 3; return; }
    ++solutions;
    if (!count_only) {
        printf("{\"type\":\"match\",\"width\":%d,\"height\":%d,\"tested_period\":%d,"
               "\"population\":%d,\"rows\":[", width,height,period,population);
        for (int y = 0; y < height; ++y) printf("%s%" PRIu32,y ? "," : "",board[0][y]);
        puts("]}");
    }
    if (limit && solutions >= limit) stopped = 1;
}

static int same_frontier(const Frontier *a, const Frontier *b) {
    return a->a == b->a && a->b == b->b && a->row == b->row &&
           a->population_key == b->population_key && a->edges == b->edges;
}

static void search(int y, int t, int population, unsigned edges) {
    int next_t = (t+1) % period;
    Row a = y > 1 ? board[t][y-2] : 0;
    Row b = y ? board[t][y-1] : 0;
    Row target = y ? board[next_t][y-1] : 0;
    /* At period one the last two rows suffice for the rule. Population and a
     * three-bit record of touched sides suffice for the remaining filters.
     * Connectivity needs the prefix geometry, so this shortcut excludes it. */
    Memo *slot = NULL;
    Frontier frontier;
    uint64_t start_count = solutions;
    if (memoize && y > 1) {
        int pruned_population = population;
        if (max_pop >= width*height && population >= min_pop)
            pruned_population = min_pop > 0 ? min_pop : !!population;
        frontier.a = a; frontier.b = b; frontier.row = y;
        frontier.population_key = pruned_population; frontier.edges = edges;
        uint32_t h = a*0x85ebca6bu ^ b*0xc2b2ae35u ^ (uint32_t)y*0x9e3779b1u ^
                     (uint32_t)pruned_population*0x27d4eb2fu ^ edges*0x165667b1u;
        slot = &memo[(h ^ (h >> 16)) & (MEMO_SIZE-1)];
        if (same_frontier(&slot->frontier,&frontier)) {
            if (UINT64_MAX-solutions < slot->count) { stopped = 3; return; }
            solutions += slot->count;
            ++memo_hits;
            return;
        }
    }
    Key k = {a,b,target,t ? 0 : on[y],t ? 0 : off[y]};
    if (statorless && t == period-1) {
        Row still_alive = board[0][y];
        for (int i = 1; i < t; ++i) still_alive &= board[i][y];
        k.off |= still_alive;
    }
    if (t == 0) {
        if (population + min_suffix[y] == max_pop) k.off = mask & ~k.on;
        if (population + max_suffix[y] == min_pop) k.on = mask & ~k.off;
    }
    Iterator *it = &iterators[y][t];
    iter_init(it, &k);
    Row c;
    while (!stopped && iter_next(it, &c)) {
        if (max_nodes && nodes >= max_nodes) { stopped = 2; return; }
        ++nodes;
        int sum = population;
        if (t == 0) {
            sum += (int)pop(c);
            if (sum + min_suffix[y+1] > max_pop || sum + max_suffix[y+1] < min_pop) continue;
            if (symmetry_x && !reverse_equal(c)) continue;
        }
        if (y == height-1 && (c & (c << 1) & (c << 2))) continue; /* Exterior birth below. */
        board[t][y] = c;
        if (y == height-1) {
            /* Check the last real row as soon as its next phase becomes known. */
            if (t) {
                Row up = y ? board[t-1][y-1] : 0;
                if (evolve(up, board[t-1][y], 0) != c << 1) continue;
            }
            if (next_t == 0 && evolve(b,c,0) != board[0][y] << 1) continue;
        }
        unsigned next_edges = edges;
        if (memoize && tight && c) {
            next_edges |= (c & 1u) | (((c >> (width-1)) & 1u) << 1);
            if (!y) next_edges |= 4u;
        }
        if (next_t) search(y,next_t,sum,next_edges);
        else if (y+1 < height) search(y+1,0,sum,next_edges);
        else found(sum);
    }
    if (slot && !stopped) {
        slot->frontier = frontier;
        slot->count = solutions - start_count;
    }
}

#include "statorless.h"

static void usage(void) {
    fputs("life-exact --width W --height H [--period P] [--population N | --min-pop N --max-pop N]\n"
          "  [--on X,Y] [--off X,Y] [--tight] [--connected] [--symmetry-x] [--any-period]\n"
          "  [--statorless] [--limit N] [--max-nodes N] [--count-only]\n"
          "Phase-zero populations, pins, and 8-connectivity; bit 0 is x=0.\n"
          "Bounds cover all phases on the infinite dead plane. Tight means their union touches all four sides.\n"
          "Default: nonempty exact/minimal period, enumerate all labeled placements and phases.\n",stderr);
}

static int number(const char *s, uint64_t *out) {
    if (!*s || *s < '0' || *s > '9') return 0;
    char *end;
    errno = 0;
    unsigned long long n = strtoull(s,&end,10);
    if (errno || *end) return 0;
    *out = (uint64_t)n;
    return 1;
}

static int invalid(const char *message) {
    fprintf(stderr,"life-exact: %s\n",message);
    usage();
    return 2;
}

static double cpu_clock(void) {
#ifdef CLOCK_PROCESS_CPUTIME_ID
    struct timespec t;
    if (clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&t) == 0)
        return (double)t.tv_sec + (double)t.tv_nsec * 1e-9;
#endif
    return (double)clock()/CLOCKS_PER_SEC;
}

int main(int argc, char **argv) {
    int pin_h = 0;
    for (int i = 1; i < argc; ++i) {
        const char *arg = argv[i];
        if (!strcmp(arg,"--help")) { usage(); return 0; }
        if (!strcmp(arg,"--tight")) { tight = 1; continue; }
        if (!strcmp(arg,"--connected")) { connected = 1; continue; }
        if (!strcmp(arg,"--symmetry-x")) { symmetry_x = 1; continue; }
        if (!strcmp(arg,"--statorless")) { statorless = 1; continue; }
        if (!strcmp(arg,"--any-period")) { any_period = 1; continue; }
        if (!strcmp(arg,"--count-only")) { count_only = 1; continue; }
        if (++i == argc) return invalid("missing value");
        if (!strcmp(arg,"--on") || !strcmp(arg,"--off")) {
            char *comma = strchr(argv[i],',');
            uint64_t x,y;
            if (!comma) return invalid("pin must be X,Y");
            *comma = 0;
            if (!number(argv[i],&x) || !number(comma+1,&y) || x >= MAX_W || y >= MAX_H)
                return invalid("pin outside supported bounds");
            (arg[3] == 'n' ? on : off)[y] |= 1u << x;
            if ((int)y+1 > pin_h) pin_h = (int)y+1;
            continue;
        }
        uint64_t n;
        if (!number(argv[i],&n)) return invalid("expected a nonnegative integer");
        if (!strcmp(arg,"--limit")) { limit = n; continue; }
        if (!strcmp(arg,"--max-nodes")) { max_nodes = n; continue; }
        if (n > MAX_W * MAX_H) return invalid("value exceeds supported bounds");
        if (!strcmp(arg,"--width")) width = (int)n;
        else if (!strcmp(arg,"--height")) height = (int)n;
        else if (!strcmp(arg,"--period")) period = (int)n;
        else if (!strcmp(arg,"--min-pop")) min_pop = (int)n;
        else if (!strcmp(arg,"--max-pop")) max_pop = (int)n;
        else if (!strcmp(arg,"--population")) min_pop = max_pop = (int)n;
        else return invalid("unknown option");
    }
    if (width < 1 || width > MAX_W || height < 1 || height > MAX_H || period < 1 || period > MAX_P)
        return invalid("supported width 1..28, height 1..128, period 1..64");
    if (pin_h > height || min_pop > max_pop) return invalid("inconsistent bounds");
    if (statorless && period == 1) return invalid("statorless oscillators need period >= 2");
    mask = (1u << width)-1;
    for (int y = height-1; y >= 0; --y) {
        if (((on[y] | off[y]) & ~mask) || (on[y] & off[y])) return invalid("inconsistent pin");
        min_suffix[y] = min_suffix[y+1] + (int)pop(on[y]);
        max_suffix[y] = max_suffix[y+1] + width - (int)pop(off[y]);
    }
    init_rule();
    memoize = count_only && period == 1 && !connected && !limit && !max_nodes;
    double start = cpu_clock();
    const char *engine = "row-transducer";
    if (min_suffix[0] <= max_pop && max_suffix[0] >= min_pop) {
        int free_cells = max_suffix[0] - min_suffix[0];
        if (period >= 2 && !max_nodes && free_cells <= 16 && 3*free_cells <= width*height) {
            engine = "pinned-bitboard";
            pinned_search();
        } else if (period == 2 && (statorless ||
                   (height >= width+2 && count_only && !connected && !limit && !max_nodes))) {
            engine = "paired-phase";
            paired_search();
        } else search(0,0,0,0);
    }
    double seconds = cpu_clock()-start;
    printf("{\"type\":\"summary\",\"solutions\":%" PRIu64 ",\"row_candidates\":%" PRIu64
           ",\"cache_hits\":%" PRIu64 ",\"row_queries\":%" PRIu64 ",\"memo_hits\":%" PRIu64 ",\"cpu_seconds\":%.6f,"
           "\"engine\":\"%s\",\"statorless\":%s,\"seed_trials\":%" PRIu64 ",\"exhaustive\":%s,\"stop\":\"%s\"}\n",
           solutions,nodes,cache_hits,lookups,memo_hits,seconds,engine,statorless ? "true" : "false",
           seed_trials,stopped ? "false" : "true",
           stopped == 1 ? "limit" : stopped == 2 ? "max_nodes" : stopped == 3 ? "count_overflow" : "complete");
    return stopped == 3 ? 3 : 0;
}
