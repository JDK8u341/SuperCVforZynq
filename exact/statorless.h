/* Included by life_exact.c after the common constraints and reporting code. */
static uint64_t seed_trials;

/* With few unpinned cells it is cheaper to generate phase zero and evolve
 * than to introduce unknown variables in the remaining phases. */
static void pinned_search(void) {
    int ys[16], free_cells = 0;
    Row bits[16];
    memcpy(board[0], on, height*sizeof(Row));
    for (int y = 0; y < height; ++y) {
        Row free_bits = mask & ~(on[y] | off[y]);
        while (free_bits) {
            bits[free_cells] = free_bits & (0u-free_bits);
            ys[free_cells++] = y;
            free_bits &= free_bits-1;
        }
    }
    int population = min_suffix[0];
    for (unsigned i = 0; i < (1u << free_cells) && !stopped; ++i) {
        if (i) {
            unsigned bit = 0;
            while (!((i >> bit) & 1u)) ++bit; /* One Gray-code change. */
            Row *row = &board[0][ys[bit]];
            *row ^= bits[bit];
            population += (*row & bits[bit]) ? 1 : -1;
        }
        ++seed_trials;
        if (!population || population < min_pop || population > max_pop) continue;
        int ok = 1;
        if (symmetry_x) for (int y = 0; y < height; ++y)
            if (!reverse_equal(board[0][y])) { ok = 0; break; }
        for (int t = 0; t < period && ok; ++t) {
            const Row *rows = board[t];
            if (evolve(0,0,rows[0]) || evolve(rows[height-1],0,0)) { ok = 0; break; }
            for (int y = 0; y < height; ++y) {
                Row next = evolve(y ? rows[y-1] : 0,rows[y],y+1 < height ? rows[y+1] : 0);
                if (next & ~(mask << 1)) { ok = 0; break; }
                if (t+1 == period) {
                    if ((next >> 1) != board[0][y]) { ok = 0; break; }
                } else board[t+1][y] = next >> 1;
            }
        }
        if (ok) found(population);
    }
}

/* Each symbol describes the same coordinate in both phases: 0 = empty,
 * 1 = phase A, 2 = phase B, 3 = live in both. Statorless removes symbol 3.
 * For every 3x3 neighborhood, determine which
 * final lower-right symbols satisfy both A->B and B->A. Tables encode
 * two-bit symbols so a window is obtained by shifting and masking. */
static uint8_t pair_rule[64][64][16];
static uint8_t last_pair_rule[64][64][16];
typedef struct { const uint8_t *rule; uint8_t pins; } PairColumn;
static PairColumn columns[MAX_H][MAX_W+2];
static uint64_t packed_rows[MAX_H];
static unsigned prefix_flags[MAX_H];
typedef struct {
    uint64_t upper, middle, count;
    unsigned row, population, flags;
} PairMemo;
static PairMemo pair_memo[MEMO_SIZE];
static int memoize_pairs, phase_swap;

static unsigned phase_bits(unsigned three, unsigned phase) {
    three >>= phase;
    return (three & 1u) | ((three >> 1) & 2u) | ((three >> 2) & 4u);
}

static void build_pair_rules(void) {
    uint8_t bottom[64][16] = {{0}};
    for (unsigned up = 0; up < 64; ++up) for (unsigned row = 0; row < 64; ++row) {
        unsigned a = phase_bits(row,0), b = phase_bits(row,1);
        unsigned na = pop(phase_bits(up,0)) + pop(a & 5);
        unsigned nb = pop(phase_bits(up,1)) + pop(b & 5);
        if (a != 7 && b != 7 &&
            (na == 3 || (na == 2 && (a & 2))) == !!(b & 2) &&
            (nb == 3 || (nb == 2 && (b & 2))) == !!(a & 2))
            bottom[up][row & 15] |= (uint8_t)(1u << (row >> 4));
    }
    for (unsigned a = 0; a < 64; ++a) for (unsigned b = 0; b < 64; ++b) {
        if (statorless && (((a & (a>>1)) | (b & (b>>1))) & 0x15u)) continue;
        const uint8_t *r0 = rule[phase_bits(a,0)][phase_bits(b,0)][(b >> 3) & 1];
        const uint8_t *r1 = rule[phase_bits(a,1)][phase_bits(b,1)][(b >> 2) & 1];
        for (unsigned s = 0; s < 16; ++s) {
            if (statorless && ((s & (s>>1)) & 5u)) continue;
            unsigned ca = r0[phase_bits(s,0)], cb = r1[phase_bits(s,1)];
            pair_rule[a][b][s] = (uint8_t)((ca & cb & 1u) |
                ((ca & 2u) * (cb & 1u)) | ((cb & 2u) * (ca & 1u) << 1) |
                ((ca & cb & 2u) << 2));
            last_pair_rule[a][b][s] = pair_rule[a][b][s] & bottom[b][s];
        }
    }
}

static void pair_row(int y, int population);

static void finish_pair(int population) {
    uint64_t before = solutions;
    found(population);
    if (!phase_swap || solutions == before || stopped) return;
    /* The two disjoint nonempty phases are distinct. Each live cell is born
     * from exactly three cells of the other phase. Counting cross-phase
     * neighbour pairs from either end gives 3|A| = 3|B|. */
    if (count_only) {
        if (solutions == UINT64_MAX) stopped = 3;
        else ++solutions;
    } else {
        Row first[MAX_H];
        memcpy(first,board[0],height*sizeof(Row));
        memcpy(board[0],board[1],height*sizeof(Row));
        memcpy(board[1],first,height*sizeof(Row));
        found(population);
        memcpy(board[1],board[0],height*sizeof(Row));
        memcpy(board[0],first,height*sizeof(Row));
    }
}

static void pair_cells(int y, int x, unsigned state, Row ra, Row rb,
                       uint64_t packed, int population) {
    const PairColumn *column = &columns[y][x];
    unsigned choices = column->rule[state] & column->pins;
    if (phase_swap && !population) choices &= ~4u;
    if (!choices || stopped) return;
    if (x == width+1) {
        if (max_nodes && nodes >= max_nodes) { stopped = 2; return; }
        ++nodes;
        if (population + min_suffix[y+1] > max_pop || population + max_suffix[y+1] < min_pop) return;
        if (symmetry_x && !reverse_equal(ra)) return;
        board[0][y] = ra; board[1][y] = rb;
        packed_rows[y] = packed;
        if (y+1 == height) finish_pair(population);
        else {
            if (memoize_pairs) {
                unsigned flags = y ? prefix_flags[y-1] : 0;
                Row active = ra | rb;
                if (tight && active)
                    flags |= (active & 1u) | (((active >> (width-1)) & 1u) << 1) | (!y ? 4u : 0u);
                if (!any_period && !statorless && ra != rb) flags |= 8;
                prefix_flags[y] = flags;
            }
            pair_row(y+1, population);
        }
        return;
    }
    unsigned history = state >> 2;
    if (choices & 1) pair_cells(y,x+1,history,ra,rb,packed,population);
    if (choices & 2) pair_cells(y,x+1,history|4,ra|(1u<<x),rb,
                                packed|(UINT64_C(1)<<(2*x)),population+1);
    if (choices & 4) pair_cells(y,x+1,history|8,ra,rb|(1u<<x),
                                packed|(UINT64_C(2)<<(2*x)),population);
    if (choices & 8) pair_cells(y,x+1,history|12,ra|(1u<<x),rb|(1u<<x),
                                packed|(UINT64_C(3)<<(2*x)),population+1);
}

static void pair_row(int y, int population) {
    uint64_t upper = y > 1 ? packed_rows[y-2] << 4 : 0;
    uint64_t middle = y ? packed_rows[y-1] << 4 : 0;
    uint64_t start = solutions;
    PairMemo key, *slot = NULL;
    if (memoize_pairs && y > 1) {
        unsigned p = (unsigned)population;
        if (max_pop >= width*height && population >= min_pop) p = min_pop ? (unsigned)min_pop : !!p;
        key.upper = upper; key.middle = middle; key.population = p;
        key.flags = prefix_flags[y-1]; key.row = (unsigned)y;
        uint32_t h = (uint32_t)(upper ^ (upper >> 32))*0x85ebca6bu ^
                     (uint32_t)(middle ^ (middle >> 32))*0xc2b2ae35u ^
                     key.row*0x9e3779b1u ^ p*0x27d4eb2fu ^ key.flags*0x165667b1u;
        slot = &pair_memo[(h ^ (h >> 16)) & (MEMO_SIZE-1)];
        if (slot->upper == upper && slot->middle == middle && slot->row == key.row &&
            slot->population == p && slot->flags == key.flags) {
            if (UINT64_MAX-solutions < slot->count) { stopped = 3; return; }
            solutions += slot->count;
            ++memo_hits;
            return;
        }
    }
    Row live = on[y], dead = off[y];
    if (population + min_suffix[y] == max_pop) dead = mask & ~live;
    if (population + max_suffix[y] == min_pop) live = mask & ~dead;
    for (int x = 0; x < width+2; ++x) {
        columns[y][x].rule = (y+1 == height ? last_pair_rule : pair_rule)[upper & 63][middle & 63];
        unsigned allowed = x >= width ? 1 : (live & 1) ? 10 : (dead & 1) ? 5 : 15;
        columns[y][x].pins = (uint8_t)(allowed & (statorless ? 7 : 15));
        upper >>= 2; middle >>= 2; live >>= 1; dead >>= 1;
    }
    ++lookups;
    pair_cells(y,0,0,0,0,0,population);
    if (slot && !stopped) {
        key.count = solutions - start;
        *slot = key;
    }
}

static void paired_search(void) {
    build_pair_rules();
    memoize_pairs = count_only && !statorless && !connected && !limit && !max_nodes;
    phase_swap = statorless && !connected && !symmetry_x && !limit && !max_nodes &&
                 !min_suffix[0] && max_suffix[0] == width*height;
    pair_row(0,0);
}
