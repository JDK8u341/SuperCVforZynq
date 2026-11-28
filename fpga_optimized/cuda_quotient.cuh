// GPU comparison with the same reflection quotient and population restriction.
// Only domain metadata is resident; all four Life steps are executed per query.
#include <vector>
struct PatternGroup {unsigned fixed, mask, first, size;};
__constant__ PatternGroup dense_groups[76];
__constant__ PatternGroup sparse_groups[768];
__device__ unsigned residuals[9402];
static unsigned sparse_grid;

static unsigned reverse4(unsigned a) {
    return ((a&1)<<3)|((a&2)<<1)|((a&4)>>1)|((a&8)>>3);
}
static int pop_bits(unsigned a) {
    int n=0;
    while(a) {a &= a-1; ++n;}
    return n;
}
static unsigned unpack_four(unsigned a) {return (a&3)|((a&12)<<1);}
static cudaError_t init_quotient() {
    std::vector<unsigned> subsets;
    unsigned start[6],size[6];
    for(int weight=0;weight<=5;++weight) {
        start[weight]=static_cast<unsigned>(subsets.size());
        for(unsigned x=0;x<(1u<<17);++x) if(pop_bits(x)==weight)
            subsets.push_back(((x&1)<<2)|((x&65534)<<4)|((x&65536)<<6));
        size[weight]=static_cast<unsigned>(subsets.size())-start[weight];
    }
    std::vector<PatternGroup> dense,sparse;
    for(unsigned p=0;p<256;++p) {
        unsigned a=p&15,b=p>>4;
        unsigned images[]={p,reverse4(a)+16*reverse4(b),b+16*a,reverse4(b)+16*reverse4(a)};
        if(p!=*std::min_element(images,images+4)) continue;
        unsigned mask=0;
        for(int k=0;k<4;++k) if(std::find(images,images+k,images[k])==images+k) mask|=1u<<k;
        dense.push_back({unpack_four(a)|(unpack_four(b)<<15),mask,0,4096});
        int rest=5-pop_bits(p);
        if(rest>=0) for(unsigned pos=0;pos<size[rest];pos+=32)
            sparse.push_back({unpack_four(a)|(unpack_four(b)<<20),mask,start[rest]+pos,
                              std::min(32u,size[rest]-pos)});
    }
    if(dense.size()!=76 || sparse.size()>768 || subsets.size()!=9402) return cudaErrorInvalidValue;
    cudaError_t rc=cudaMemcpyToSymbol(dense_groups,dense.data(),dense.size()*sizeof(PatternGroup));
    if(rc!=cudaSuccess) return rc;
    rc=cudaMemcpyToSymbol(sparse_groups,sparse.data(),sparse.size()*sizeof(PatternGroup));
    if(rc!=cudaSuccess) return rc;
    sparse_grid=static_cast<unsigned>(sparse.size());
    return cudaMemcpyToSymbol(residuals,subsets.data(),subsets.size()*sizeof(unsigned));
}
template<int h>
__device__ unsigned reflected(unsigned seed,int direction) {
    unsigned result=0;
    #pragma unroll
    for(int y=0;y<h;++y) {
        unsigned r=(seed>>(5*y))&31;
        if(direction&1) r=__brev(r)>>27;
        result|=r<<(5*((direction&2)?h-1-y:y));
    }
    return result;
}
template<bool sparse>
__global__ void quotient_four(U64 *out) {
    int y=threadIdx.x&15;
    unsigned mask=65535u<<(threadIdx.x&16);
    PatternGroup d=sparse?sparse_groups[blockIdx.x]:dense_groups[blockIdx.y];
    unsigned base=(threadIdx.x>>4)*2+(sparse?0:blockIdx.x*32);
    if(base>=d.size) return;
    unsigned rank=base+(y&1), id=0;
    if(y<2 && rank<d.size) {
        unsigned r=sparse?residuals[d.first+rank]:
                   (((rank&1)<<2)|((rank&2046)<<4)|((rank&2048)<<6));
        id=d.fixed|r;
    }
    unsigned s0=__shfl_sync(mask,id,0,16),s1=__shfl_sync(mask,id,1,16);
    unsigned initial=seed_row(s0,y)|(seed_row(s1,y)<<16),board=initial;
    #pragma unroll
    for(int t=0;t<4;++t) board=next_row(board,mask);
    unsigned up=__shfl_sync(mask,initial,(y+15)&15,16);
    unsigned down=__shfl_sync(mask,initial,(y+1)&15,16);
    #pragma unroll
    for(int k=0;k<4;++k) {
        if(d.mask&(1u<<k)) {
            unsigned src=(k&2)?down:up;
            unsigned diff=board^((k&1)?(src>>1):(src<<1));
            bool ok0=__all_sync(mask,(diff&65535)==0);
            bool ok1=__all_sync(mask,(diff>>16)==0);
            if(y==0 && s0 && ok0) hit(reflected<sparse?5:4>(s0,k),out);
            if(y==1 && s1 && ok1) hit(reflected<sparse?5:4>(s1,k),out);
        }
    }
}
