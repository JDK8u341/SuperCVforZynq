// Same temporal symbols, neighborhood scan, vacuum halo and primitive periods
// as the PL. CUDA partitions the first row into disjoint assignments.
#include <cstdint>
#include <cstring>
#include <new>
#include "oscillator_verify.h"
#ifdef __CUDACC__
#include <cuda_runtime.h>
#define HD __host__ __device__
#else
#define HD
#endif
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif
using U=uint32_t;
using W=unsigned long long;
struct Config { U w,h,p,statorless; W on,off; };
struct Frame { U hist[4],x,y,choices,flags; };
struct Output { W seed; U found,exhausted; };
// Small boxes: evolve a complete phase-zero assignment and reject a birth in
// the surrounding halo immediately. Cells use a six-bit padded row stride.
struct SmallLayout { U pins,free; W inside; };
HD static W spread(U seed) {
    return W(seed&15)<<7 | W((seed>>4)&15)<<13 | W((seed>>8)&15)<<19 | W(seed>>12)<<25;
}
HD static bool oscillator(const unsigned char *table,Config c,SmallLayout box,U seed) {
    W initial=spread(seed),state=initial,common=initial;
    for(U t=1;t<=c.p;t++) {
        W next=0;
        for(U y=0;y<c.h+2;y++) {
            U top=y ? U(state>>(6*(y-1)))&63 : 0;
            U mid=U(state>>(6*y))&63;
            U bot=U(state>>(6*(y+1)))&63;
            top<<=1;mid<<=1;bot<<=1;
            for(U x=0;x<c.w+2;x++,top>>=1,mid>>=1,bot>>=1)
                if(table[(top&7)|((mid&7)<<3)|((bot&7)<<6)])next|=W(1)<<(6*y+x);
        }
        if(!next || (next&~box.inside) || (next==initial)!=(t==c.p))return false;
        common&=next;
        state=next;
    }
    return !c.statorless || !common;
}
HD static W output_seed(U s) {
    return W(s&15) | W((s>>4)&15)<<8 | W((s>>8)&15)<<16 | W(s>>12)<<24;
}
HD static U lowest(U n) {
#ifdef __CUDA_ARCH__
    return __ffs(n)-1;
#elif defined(_MSC_VER) && !defined(__clang__)
    U bit=0;while(!(n&1)){n>>=1;++bit;}return bit;
#else
    return __builtin_ctz(n);
#endif
}
HD static void explore(const unsigned char *table,Config c,U prefix,U prefix_cells,
                       Output *result,U visit_limit) {
    Frame stack[64],f={};
    U sp=0,active=(1u<<c.p)-1,visits=0;
    W seed=0;
    bool retry=false;
    while(true) {
        if(++visits>visit_limit) {
#ifdef __CUDA_ARCH__
            atomicExch(&result->exhausted,0u);
#else
            result->exhausted=0;
#endif
            return;
        }
#ifdef __CUDA_ARCH__
        if((visits&63)==1 && atomicAdd(&result->found,0u))return;
#endif
        bool inside=f.x<c.w && f.y<c.h;
        U idx=(f.y&7)*8+(f.x&7);
        if(!retry) {
            U candidates=inside ? (1u<<(active+1))-1 : 1;
            if(inside) {
                if(c.on>>idx&1)candidates&=0xaaaa;
                if(c.off>>idx&1)candidates&=0x5555;
                if(c.statorless)candidates&=~(1u<<active);
                if(f.y==0 && f.x<prefix_cells)candidates&=1u<<((prefix>>(f.x*c.p))&active);
            }
            const U lanes[4]={0xaaaa,0xcccc,0xf0f0,0xff00};
            for(U p=0;p<c.p && candidates;++p) {
                U h=f.hist[p], target=(f.hist[p+1==c.p?0:p+1]>>10)&1;
                // Bit 0 of each three-bit row is the oldest (leftmost) cell.
                U key=((h>>21)&1)|((h>>19)&2)|((h>>17)&4)|
                    ((h>>8)&8)|((h>>6)&16)|((h>>4)&32)|((h&1)<<7)|((h&2)<<5);
                if(table[key]!=target)candidates&=lanes[p];
                if(table[key+256]!=target)candidates&=~lanes[p];
            }
            f.choices=candidates;
        }
        retry=false;
        if(!f.choices) {
            if(!sp)return;
            f=stack[--sp];retry=true;continue;
        }
        U s=lowest(f.choices);
        f.choices&=f.choices-1;
        if(f.choices)stack[sp++]=f;
        if(inside) {
            W bit=1ull<<idx;
            seed=(seed&~bit)|(s&1?bit:0);
        }
        for(U p=0;p<c.p;++p)f.hist[p]=(f.hist[p]<<1)|((s>>p)&1);
        f.flags|=(s&1) | ((s!=0 && s!=active)?2:0) | (((s^(s>>2))&3)?4:0);
        if(++f.x==10){f.x=0;++f.y;}
        if(f.y==c.h+2) {
            if((f.flags&1) && (c.p==1 || (f.flags&(c.p==4?4:2)))) {
#ifdef __CUDA_ARCH__
                if(atomicCAS(&result->found,0u,1u)==0)result->seed=seed;
#else
                result->found=1;result->seed=seed;
#endif
                return;
            }
            if(!sp)return;
            f=stack[--sp];retry=true;
        }
    }
}
#ifdef __CUDACC__
__global__ void find_seed(const unsigned char *table,Config c,Output *out,U prefix_cells,U cap) {
    U prefix=blockIdx.x*blockDim.x+threadIdx.x;
    if(prefix<(1u<<(prefix_cells*c.p)))explore(table,c,prefix,prefix_cells,out,cap);
}
__global__ void find_small(const unsigned char *table,Config c,SmallLayout box,Output *out,U n) {
    U id=blockIdx.x*blockDim.x+threadIdx.x;
    if(id>=n || atomicAdd(&out->found,0u))return;
    U seed=box.pins;
    for(U bits=box.free;bits;bits&=bits-1,id>>=1)
        if(id&1)seed|=bits&-bits;
    if(seed && oscillator(table,c,box,seed) && atomicCAS(&out->found,0u,1u)==0)
        out->seed=output_seed(seed);
}
#endif
struct Plan {
    unsigned char table[512];
#ifdef __CUDACC__
    unsigned char *device=nullptr;
    Output *out=nullptr;
#endif
};
API void frontier_free(Plan *p) {
    if(!p)return;
#ifdef __CUDACC__
    cudaFree(p->device);cudaFree(p->out);
#endif
    delete p;
}
API Plan *frontier_open(const unsigned char *table) {
    auto p=new(std::nothrow) Plan{};
    if(!p || table[0]){delete p;return nullptr;}
    std::memcpy(p->table,table,512);
#ifdef __CUDACC__
    if(cudaMalloc(&p->device,512)!=cudaSuccess || cudaMalloc(&p->out,sizeof(Output))!=cudaSuccess ||
       cudaMemcpy(p->device,table,512,cudaMemcpyHostToDevice)!=cudaSuccess){frontier_free(p);return nullptr;}
#endif
    return p;
}
API int frontier_first(Plan *p,U w,U h,U period,U statorless,W on,W off,U cap,W *seed) {
    if(!p || !seed || w<1 || w>8 || h<1 || h>8 || period<1 || period>4 || statorless>1 || !cap || cap==UINT32_MAX ||
       (on&off) || (period==1 && statorless))return -1;
    W valid=0;
    for(U y=0;y<h;y++)valid|=W((1u<<w)-1)<<(8*y);
    if((on|off)&~valid)return -1;
    Config c={w,h,period,statorless,on,off};
    Output out={0,0,1};
#ifdef __CUDACC__
    U cells=8/period;if(cells>w)cells=w;
    U threads=1u<<(cells*period);
    if(cudaMemcpy(p->out,&out,sizeof(out),cudaMemcpyHostToDevice)!=cudaSuccess)return -1;
    find_seed<<<(threads+63)/64,64>>>(p->device,c,p->out,cells,cap);
    if(cudaMemcpy(&out,p->out,sizeof(out),cudaMemcpyDeviceToHost)!=cudaSuccess)return -1;
#else
    explore(p->table,c,0,0,&out,cap);
#endif
    *seed=out.seed;
    if(out.found && verify_oscillator(p->table,w,h,period,statorless,on,off,*seed))return -3;
    return out.found?1:out.exhausted?0:2;
}

API int orbit_first(Plan *p,U w,U h,U period,U statorless,W on,W off,U cap,W *answer) {
    if(!p || !answer || w<1 || w>4 || h<1 || h>4 || period<1 || period>4 || statorless>1 ||
       (on&off) || (period==1 && statorless))return -1;
    Config c={w,h,period,statorless,on,off};
    SmallLayout box={};
    U n=1;
    W valid=0;
    for(U y=0;y<h;y++)for(U x=0;x<w;x++) {
        W bit=W(1)<<(8*y+x);
        U compact=1u<<(4*y+x);
        valid|=bit;
        box.inside|=spread(compact);
        if(on&bit)box.pins|=compact;
        else if(!(off&bit)){box.free|=compact;n*=2;}
    }
    if((on|off)&~valid)return -1;
    *answer=0;
    if(n>cap)return 2;
#ifdef __CUDACC__
    Output out={0,0,1};
    if(cudaMemcpy(p->out,&out,sizeof(out),cudaMemcpyHostToDevice)!=cudaSuccess)return -1;
    find_small<<<(n+127)/128,128>>>(p->device,c,box,p->out,n);
    if(cudaMemcpy(&out,p->out,sizeof(out),cudaMemcpyDeviceToHost)!=cudaSuccess)return -1;
    *answer=out.seed;
    if(out.found && verify_oscillator(p->table,w,h,period,statorless,on,off,*answer))return -3;
    return out.found?1:0;
#else
    U subset=0;
    do {
        U seed=box.pins|subset;
        if(seed && oscillator(p->table,c,box,seed)){
            *answer=output_seed(seed);
            return verify_oscillator(p->table,w,h,period,statorless,on,off,*answer) ? -3 : 1;
        }
        subset=(subset-box.free)&box.free;
    } while(subset);
    return 0;
#endif
}
