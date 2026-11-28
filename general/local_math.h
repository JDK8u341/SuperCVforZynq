#ifndef GENERAL_LOCAL_MATH_H
#define GENERAL_LOCAL_MATH_H
#ifdef __CUDACC__
#define LOCAL_FN static __host__ __device__ inline
#else
#define LOCAL_FN static inline
#endif
typedef struct { int known, unknown, center; } LocalCell;
LOCAL_FN unsigned neighbor_choices(int n,int k) {
    if (k<0 || k>n) return 0;
    switch(k) {
        case 0:return 1;
        case 1:return (unsigned)n;
        case 2:return (unsigned)(n*(n-1))/2;
        case 3:return (unsigned)(n*(n-1)*(n-2))/6;
        default:return 0;
    }
}
LOCAL_FN unsigned local_count(LocalCell c,int alive) {
    unsigned exactly3=neighbor_choices(c.unknown,3-c.known);
    unsigned exactly2=neighbor_choices(c.unknown,2-c.known);
    unsigned n=exactly3+(c.center==1?exactly2:c.center==2?exactly3+exactly2:0);
    return alive ? n : (1u<<(c.unknown+(c.center==2)))-n;
}
/* Little-endian exact product. The caller proves that words can hold 2^bits. */
LOCAL_FN void local_product(const LocalCell *cells,int n,unsigned ignored,unsigned long long mask,
                            unsigned words,unsigned *out) {
    for(unsigned j=0;j<words;++j) out[j]=0;
    unsigned low=ignored/32,used=low+1;
    out[low]=1u<<(ignored%32);
    for(int i=0;i<n;++i) {
        unsigned term=local_count(cells[i],(mask>>i)&1u);
        unsigned long long carry=0;
        for(unsigned j=low;j<used;++j) {
            unsigned long long v=(unsigned long long)out[j]*term+carry;
            out[j]=(unsigned)v; carry=v>>32;
        }
        if(carry) out[used++]=(unsigned)carry;
    }
}
#endif
