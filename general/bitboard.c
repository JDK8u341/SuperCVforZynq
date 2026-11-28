/* Whole-plane Life constrained to the proven finite light cone of a finite seed. */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "local_math.h"
#ifdef _WIN32
#include <windows.h>
#define API __declspec(dllexport)
#else
#define API
#endif

typedef uint32_t Word;
typedef struct { int word; Word bit; } Site;
typedef struct { int at, lo, hi, exact, live_begin, live_end, dead_end; } Check;
typedef struct { int at, source, dx, dy; } Shift;
typedef struct {
    int words, height, horizon, nfree, nfixed, nchecks, nshifts, nsnap;
    int init_top, init_bottom, init_left, init_right;
    const Site *free_sites, *fixed_sites, *masks;
    const Check *checks;
    const Shift *shifts;
    const int *save;
} Plan;

static double seconds(void) {
#ifdef _WIN32
    LARGE_INTEGER n, hz;
    QueryPerformanceCounter(&n); QueryPerformanceFrequency(&hz);
    return (double)n.QuadPart / (double)hz.QuadPart;
#else
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + 1e-9 * t.tv_nsec;
#endif
}

static inline void triple(const Word *r, int x, int w, Word *low, Word *high) {
    Word mid = r[x];
    Word l = (mid << 1) | (x ? r[x-1] >> 31 : 0);
    Word h = (mid >> 1) | (x+1 < w ? r[x+1] << 31 : 0);
    *low = l ^ mid ^ h;
    *high = (l & h) | (mid & (l | h));
}

static void step(const Plan *p, const Word *cur, Word *out, int t) {
    const int w = p->words;
    const int y0 = p->init_top-t, y1 = p->init_bottom+t;
    const int x0 = (p->init_left-t)/32, x1 = (p->init_right+t)/32;
    for (int x=x0; x<=x1; ++x) {
        Word a,b,c,d,e,f;
        triple(cur + (y0-1)*w,x,w,&a,&d);
        triple(cur + y0*w,x,w,&b,&e);
        for (int y=y0; y<=y1; ++y) {
            triple(cur + (y+1)*w,x,w,&c,&f);
            Word lo = a ^ b ^ c, lc = (a & b) | (c & (a | b));
            Word hi = d ^ e ^ f, hc = (d & e) | (f & (d | e));
            Word three = lo & ~hc & (hi ^ lc);
            Word four = ~lo & ((hc & ~hi & ~lc) | (~hc & hi & lc));
            out[y*w+x] = three | (cur[y*w+x] & four);
            a=b; b=c; d=e; e=f;
        }
    }
}

static unsigned population(const Word *s, int size) {
    unsigned n = 0;
    for (int i=0; i<size; ++i) n += __builtin_popcount(s[i]);
    return n;
}

static int check(const Plan *p, const Check *c, const Word *s, int size) {
    for (int i=c->live_begin; i<c->dead_end; ++i) {
        Site m=p->masks[i];
        if (!!(s[m.word] & m.bit) != (i < c->live_end)) return 0;
    }
    if (c->lo || c->hi < size*32 || c->exact >= 0) {
        int n=(int)population(s,size);
        if (n<c->lo || n>c->hi || (c->exact>=0 && n!=c->exact)) return 0;
    }
    return 1;
}

static int shifted(const Plan *p, const Word *a, const Word *b, const Shift *q) {
    const int w=p->words, h=p->height, n=w*h;
    if (!q->dx && !q->dy) return memcmp(a,b,n*sizeof(Word))==0;
    /* Equal populations detect any live bits shifted past the allocated region. */
    if (population(a,n)!=population(b,n)) return 0;
    const int whole=q->dx>=0 ? q->dx/32 : -((-q->dx+31)/32);
    const int bit=q->dx-32*whole;
    for (int y=0; y<h; ++y) {
        const int sy=y-q->dy;
        for (int x=0; x<w; ++x) {
            const int sx=x-whole;
            Word v=0;
            if (sy>=0 && sy<h) {
                const Word *r=a+sy*w;
                if (sx>=0 && sx<w) v=r[sx]<<bit;
                if (bit && sx>0 && sx<=w) v|=r[sx-1]>>(32-bit);
            }
            if (v!=b[y*w+x]) return 0;
        }
    }
    return 1;
}

/* Caller supplies a contiguous range or a fixed-weight Gosper sequence. */
API int general_scan(const Plan *p, Word first, int weight, int count,
                     Word *ids, int capacity, int stop_after, double budget,
                     int *processed, int *hits, Word *following) {
    int size=p->words*p->height;
    size_t bytes=(size_t)size*sizeof(Word);
    Word *mem=calloc((size_t)size*(3+p->nsnap),sizeof(Word));
    if (!mem) return -1;
    const double until=budget>0 ? seconds()+budget : 0;
    Word *base=mem+2*size, *saved=base+size;
    for (int i=0; i<p->nfixed; ++i) {
        Site s=p->fixed_sites[i]; base[s.word]|=s.bit;
    }
    int done=0, found=0, status=0;
    Word id=first;
    for (; done<count; ) {
        if (until && (done&15)==0 && seconds()>=until) {status=1; break;}
        Word *cur=mem, *next=mem+size;
        memcpy(cur,base,bytes); memset(next,0,bytes);
        for (Word bits=id; bits; bits&=bits-1) {
            Site s=p->free_sites[__builtin_ctz(bits)]; cur[s.word]|=s.bit;
        }
        int ok=1, ci=0, si=0;
        for (int t=0; ok && t<=p->horizon; ++t) {
            if (until && t && (t&15)==0 && seconds()>=until) {status=1; ok=0; break;}
            if (p->save[t]>=0) memcpy(saved + (size_t)p->save[t]*size,cur,bytes);
            while (ok && ci<p->nchecks && p->checks[ci].at==t)
                ok=check(p,&p->checks[ci++],cur,size);
            while (ok && si<p->nshifts && p->shifts[si].at==t) {
                const Shift *q=p->shifts+si++;
                ok=shifted(p,saved+(size_t)q->source*size,cur,q);
            }
            if (ok && t<p->horizon) {
                step(p,cur,next,t+1);
                Word *swap=cur; cur=next; next=swap;
            }
        }
        if (status==1) break;
        if (ok) {
            if (found<capacity) ids[found]=id;
            ++found;
        }
        if (weight<0 || id==0) ++id;
        else {
            Word low=id & (0u-id), next_id=id+low;
            id=next_id | (((next_id^id)>>2)/low);
        }
        ++done;
        if (stop_after && found>=stop_after) break;
    }
    free(mem);
    *hits=found; *processed=done; *following=id;
    return status;
}

/* Phase descriptors and surviving seed ranges are immutable between requests.
   A single future checkpoint population interval may change at execution. */
API int general_prepared_count(const Plan *p,Word first,int weight,int count,
                               int index,int lower,int upper) {
    Plan shape=*p;
    Check *copy=NULL;
    if (index>=0) {
        if (index>=p->nchecks) return -1;
        copy=malloc((size_t)p->nchecks*sizeof(Check));
        if (!copy) return -1;
        memcpy(copy,p->checks,(size_t)p->nchecks*sizeof(Check));
        copy[index].lo=lower; copy[index].hi=upper;
        shape.checks=copy;
    }
    int done=0,hits=0; Word after=0;
    int status=general_scan(&shape,first,weight,count,NULL,0,0,0,&done,&hits,&after);
    free(copy);
    return !status && done==count ? hits : -1;
}

API void general_local_counts(const LocalCell *cells,int n,uint64_t template_bits,Word *out) {
    for (int i=0;i<n;++i) out[i]=local_count(cells[i],(template_bits>>i)&1u);
}
API int general_local_batch(const LocalCell *cells,int n,unsigned ignored,unsigned words,
                            int count,const uint64_t *masks,Word *out) {
    for(int i=0;i<count;++i) {
        if(n<64 && masks[i]>>n) return -1;
        local_product(cells,n,ignored,masks[i],words,out+(size_t)i*words);
    }
    return 0;
}
