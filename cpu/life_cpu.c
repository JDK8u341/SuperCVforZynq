/* ARMv7 NEON and portable scalar engines for the 16x16 guarded Life query. */
#include <stdint.h>
#include <string.h>

#define MOD (1u << 25)
#define SEED_BITS (MOD-1u)
typedef uint16_t Row;
typedef struct {
    uint32_t first, count, stride, seed_mask, transient, period;
    int32_t dx, dy;
    uint32_t min_pop, max_pop, primitive;
    Row fixed[16], live[16], dead[16];
} Query;
typedef struct {
    uint32_t hits, samples, state_trials;
} Result;

#if defined(__ARM_NEON) && !defined(LIFE_SCALAR)
#include <arm_neon.h>
typedef uint16x8_t V;
typedef struct { V low, high; } Tile;
static inline Tile intersection(Tile a, Tile b) {
    Tile out = {vandq_u16(a.low,b.low),vandq_u16(a.high,b.high)};
    return out;
}
const char *life_cpu_engine(void) { return "armv7-neon"; }
static inline Tile load(const Row *r) {
    Tile t = {vld1q_u16(r),vld1q_u16(r+8)};
    return t;
}
static inline void store(Row *r, Tile t) { vst1q_u16(r,t.low); vst1q_u16(r+8,t.high); }
static inline int nonzero(V v) {
    uint16x4_t r = vorr_u16(vget_low_u16(v),vget_high_u16(v));
    uint32x2_t d = vreinterpret_u32_u16(r);
    return (vget_lane_u32(d,0) | vget_lane_u32(d,1)) != 0;
}
static inline int edge(Tile t) {
    return vgetq_lane_u16(t.low,0) || vgetq_lane_u16(t.high,7) ||
           nonzero(vandq_u16(vorrq_u16(t.low,t.high),vdupq_n_u16(0x8001)));
}
static inline int equal(Tile a, Tile b) {
    return !nonzero(vorrq_u16(veorq_u16(a.low,b.low),veorq_u16(a.high,b.high)));
}
static inline int masks_ok(Tile t, Tile live, Tile dead) {
    V miss = vorrq_u16(vbicq_u16(live.low,t.low),vbicq_u16(live.high,t.high));
    V wrong = vorrq_u16(vandq_u16(dead.low,t.low),vandq_u16(dead.high,t.high));
    return !nonzero(vorrq_u16(miss,wrong));
}
static inline unsigned population(Tile t) {
    uint8x16_t p = vaddq_u8(vcntq_u8(vreinterpretq_u8_u16(t.low)),
                            vcntq_u8(vreinterpretq_u8_u16(t.high)));
    uint32x4_t q = vpaddlq_u16(vpaddlq_u8(p));
    uint32x2_t s = vadd_u32(vget_low_u32(q),vget_high_u32(q));
    return vget_lane_u32(s,0) + vget_lane_u32(s,1);
}
typedef struct { V pair_sum, pair_carry, triple_sum, triple_carry; } Horizontal;
static inline Horizontal horizontal(V center) {
    V w = vshlq_n_u16(center,1), e = vshrq_n_u16(center,1);
    Horizontal h;
    h.pair_sum = veorq_u16(w,e); h.pair_carry = vandq_u16(w,e);
    h.triple_sum = veorq_u16(h.pair_sum,center);
    h.triple_carry = vorrq_u16(h.pair_carry,vandq_u16(h.pair_sum,center));
    return h;
}
static inline V next8(V center, Horizontal h, V up_sum, V down_sum, V up_carry, V down_carry) {
    V ac = veorq_u16(up_sum,down_sum);
    V ones = veorq_u16(ac,h.pair_sum);
    V carry = vorrq_u16(vandq_u16(up_sum,down_sum),vandq_u16(ac,h.pair_sum));
    V u = veorq_u16(up_carry,down_carry), twos = veorq_u16(u,h.pair_carry);
    V four = vorrq_u16(vandq_u16(up_carry,down_carry),vandq_u16(u,h.pair_carry));
    four = vorrq_u16(four,vandq_u16(twos,carry));
    return vbicq_u16(vandq_u16(veorq_u16(twos,carry),vorrq_u16(ones,center)),four);
}
static inline Tile step(Tile t) {
    Horizontal l = horizontal(t.low), h = horizontal(t.high);
    V z = vdupq_n_u16(0);
    Tile n;
    n.low = next8(t.low,l,vextq_u16(z,l.triple_sum,7),vextq_u16(l.triple_sum,h.triple_sum,1),
                  vextq_u16(z,l.triple_carry,7),vextq_u16(l.triple_carry,h.triple_carry,1));
    n.high = next8(t.high,h,vextq_u16(l.triple_sum,h.triple_sum,7),vextq_u16(h.triple_sum,z,1),
                   vextq_u16(l.triple_carry,h.triple_carry,7),vextq_u16(h.triple_carry,z,1));
    return n;
}
#else
typedef struct { Row r[16]; } Tile;
static inline Tile intersection(Tile a, Tile b) {
    for (unsigned y=0; y<16; ++y) a.r[y] &= b.r[y];
    return a;
}
const char *life_cpu_engine(void) { return "scalar-bitboard"; }
static inline Tile load(const Row *r) { Tile t; memcpy(t.r,r,sizeof(t.r)); return t; }
static inline void store(Row *r, Tile t) { memcpy(r,t.r,sizeof(t.r)); }
static inline int edge(Tile t) {
    Row sides = 0;
    for (unsigned y=1; y<15; ++y) sides |= t.r[y];
    return t.r[0] || t.r[15] || (sides & 0x8001);
}
static inline int equal(Tile a, Tile b) { return !memcmp(a.r,b.r,sizeof(a.r)); }
static inline int masks_ok(Tile t, Tile live, Tile dead) {
    for (unsigned i=0; i<16; ++i)
        if ((live.r[i] & ~t.r[i]) || (dead.r[i] & t.r[i])) return 0;
    return 1;
}
static inline unsigned population(Tile t) {
    unsigned n = 0;
    for (unsigned i=0; i<16; ++i) n += __builtin_popcount(t.r[i]);
    return n;
}
static inline Tile step(Tile t) {
    Tile n;
    unsigned sum[18] = {0}, carry[18] = {0}, sx[16], cx[16];
    for (unsigned y=0; y<16; ++y) {
        unsigned r=t.r[y], left=r<<1, right=r>>1;
        sx[y]=left^right; cx[y]=left&right;
        sum[y+1]=sx[y]^r; carry[y+1]=cx[y] | (sx[y]&r);
    }
    for (unsigned y=0; y<16; ++y) {
        unsigned ac=sum[y]^sum[y+2], ones=ac^sx[y];
        unsigned c=(sum[y]&sum[y+2]) | (ac&sx[y]);
        unsigned u=carry[y]^carry[y+2], twos=u^cx[y];
        unsigned four=(carry[y]&carry[y+2]) | (u&cx[y]) | (twos&c);
        n.r[y]=(Row)(~four & (twos^c) & (ones|t.r[y]));
    }
    return n;
}
#endif

typedef struct {
    const Query *q;
    int statorless;
    Tile live, dead;
    uint32_t variable, must_one, must_zero, fixed_pop, guard_after;
    uint32_t *sample, capacity;
    Result out;
} Search;

static int advance(Tile *tile, uint32_t steps, uint32_t elapsed, uint32_t guard_after) {
    Tile previous = *tile;
    for (uint32_t i=1; i<=steps; ++i) {
        Tile next = step(*tile);
        if (elapsed+i >= guard_after && edge(next)) return 0;
        if (steps >= 8) {
            if (equal(next,*tile)) return 1;
            if (i>=2 && equal(next,previous)) {
                if (!((steps-i)&1)) *tile=next;
                return 1;
            }
        }
        previous=*tile; *tile=next;
    }
    return 1;
}

static Tile translated(Tile t, int dx, int dy) {
    if (!(dx || dy)) return t;
    Row input[16], output[16] = {0};
    store(input,t);
    for (int y=0; y<16; ++y) {
        int dest=y+dy;
        if (dest>=0 && dest<16)
            output[dest] = dx<0 ? input[y]>>1 : dx>0 ? (Row)(input[y]<<1) : input[y];
    }
    return load(output);
}

static int matches(Search *s, uint32_t seed) {
    const Query *q=s->q;
    Row rows[16];
    memcpy(rows,q->fixed,sizeof(rows));
    uint32_t bits=seed & s->variable;
    for (unsigned i=5; i<10; ++i) { rows[i] |= (bits&31)<<5; bits >>= 5; }
    Tile tile=load(rows);
    ++s->out.state_trials;
    if (q->transient) {
        if (!advance(&tile,q->transient,0,s->guard_after)) return 0;
        if (!masks_ok(tile,s->live,s->dead)) return 0;
        unsigned n=population(tile);
        if (n<q->min_pop || n>q->max_pop) return 0;
    }
    /* At T=0 the compiled seed constraints have already checked the features. */
    if (!q->period) return 1;
    if (q->primitive && q->period>1) {
        Tile capture=tile, previous=tile, persistent=tile;
        for (uint32_t i=1; i<=q->period; ++i) {
            Tile next=step(tile);
            if (q->transient+i >= s->guard_after && edge(next)) return 0;
            if (equal(next,capture)) return i==q->period && (!s->statorless || !population(persistent));
            if (s->statorless) persistent=intersection(persistent,next);
            if (q->period>=8 && (equal(next,tile) || (i>=2 && equal(next,previous)))) return 0;
            previous=tile; tile=next;
        }
        return 0;
    }
    Tile want=translated(tile,q->dx,q->dy);
    return advance(&tile,q->period,q->transient,s->guard_after) && equal(tile,want);
}

static void span_hit(Search *s, uint32_t first, uint32_t stride, uint32_t n) {
    s->out.hits += n;
    uint32_t take=s->capacity-s->out.samples;
    if (take>n) take=n;
    for (uint32_t i=0;i<take;++i)
        s->sample[s->out.samples++]=(first+i*stride)&SEED_BITS;
}

static void accepted_range(Search *s, uint32_t lo, uint32_t hi, uint32_t free_bits) {
    const Query *q=s->q;
    if (!q->period && !q->transient) { span_hit(s,lo,1,hi-lo); return; }
    if (!(s->variable & free_bits)) {
        if (matches(s,lo)) span_hit(s,lo,1,hi-lo);
        return;
    }
    for (uint32_t seed=lo;seed<hi;++seed)
        if (matches(s,seed)) span_hit(s,seed,1,1);
}

/* Enumerate a contiguous integer interval in ID order. A prefix stands for
 * every possible suffix; constrained bits and a population interval bound
 * can reject the entire prefix or pass its whole range to the simulator. */
static void prefixes(Search *s,uint32_t base,uint32_t size,uint32_t lo,uint32_t hi,
                     uint32_t active_pop,uint32_t free_pop) {
    if (hi<=base || lo>=base+size) return;
    uint32_t free_bits=size-1, set=base & ~free_bits;
    if ((s->must_one & ~(set|free_bits)) || (s->must_zero & set)) return;
    if (active_pop>s->q->max_pop || active_pop+free_pop<s->q->min_pop) return;
    if (!((s->must_zero|s->must_one)&free_bits) &&
        active_pop>=s->q->min_pop && active_pop+free_pop<=s->q->max_pop) {
        accepted_range(s,base<lo?lo:base,hi<base+size?hi:base+size,free_bits);
        return;
    }
    uint32_t half=size>>1, active=!!(half & s->variable);
    prefixes(s,base,half,lo,hi,active_pop,free_pop-active);
    prefixes(s,base+half,half,lo,hi,active_pop+active,free_pop-active);
}

static int compile_query(Search *s) {
    const Query *q=s->q;
    if (edge(load(q->fixed))) return 0;
    s->live=load(q->live); s->dead=load(q->dead);
    s->fixed_pop=population(load(q->fixed));
    s->guard_after=16;
    for (unsigned y=0; y<16; ++y) {
        Row possible=q->fixed[y], holes=0;
        if (y>=5 && y<=9) {
            unsigned at=(y-5)*5;
            holes=(Row)(((q->seed_mask>>at)&31u)<<5) & ~possible;
            s->variable |= (((uint32_t)holes>>5)&31u)<<at;
            if (!q->transient) {
                s->must_one |= (((uint32_t)(q->live[y]&holes)>>5)&31u)<<at;
                s->must_zero |= (((uint32_t)(q->dead[y]&holes)>>5)&31u)<<at;
            }
        }
        possible |= holes;
        if (!q->transient && ((q->live[y]&~possible) || (q->dead[y]&q->fixed[y]))) return 0;
        for (unsigned x=0; x<16; ++x) if (possible & (1u<<x)) {
            unsigned d=x<15-x?x:15-x, v=y<15-y?y:15-y;
            if (v<d) d=v;
            if (d<s->guard_after) s->guard_after=d;
        }
    }
    return 1;
}

/* Caller validates q and supplies sample capacity, caller owns both buffers.
 * Exhaustive statistics for this chunk, plus the first capacity seed IDs. */
static void scan(const Query *q, uint32_t *sample, uint32_t capacity, Result *result, int statorless) {
    Search s={0};
    s.q=q; s.sample=sample; s.capacity=capacity; s.statorless=statorless;
    if (q->count && compile_query(&s)) {
        unsigned available=__builtin_popcount(s.variable);
        if (!q->transient && q->stride==1) {
            uint32_t end=q->first+q->count;
            prefixes(&s,0,MOD,q->first,end<MOD?end:MOD,s.fixed_pop,available);
            if (end>MOD) prefixes(&s,0,MOD,0,end-MOD,s.fixed_pop,available);
        } else if (!s.variable) {
            if ((q->transient || (s.fixed_pop>=q->min_pop && s.fixed_pop<=q->max_pop)) &&
                matches(&s,q->first)) span_hit(&s,q->first,q->stride,q->count);
        } else {
            uint32_t id=q->first;
            for (uint32_t i=0;i<q->count;++i,id=(id+q->stride)&SEED_BITS) {
                if (!q->transient) {
                    if ((s.must_one & ~id) || (s.must_zero & id)) continue;
                    unsigned n=s.fixed_pop+__builtin_popcount(id & s.variable);
                    if (n<q->min_pop || n>q->max_pop) continue;
                    if (!q->period) { span_hit(&s,id,1,1); continue; }
                }
                if (matches(&s,id)) span_hit(&s,id,1,1);
            }
        }
    }
    *result=s.out;
}

void life_cpu_scan(const Query *q, uint32_t *sample, uint32_t capacity, Result *result) {
    scan(q,sample,capacity,result,0);
}

void life_cpu_scan_statorless(const Query *q, uint32_t *sample, uint32_t capacity, Result *result) {
    scan(q,sample,capacity,result,1);
}
