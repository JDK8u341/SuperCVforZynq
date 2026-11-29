// Four adjacent output cells per table lookup. Each address comprises six
// cells in each of three rows. CPU and CUDA use the same runtime rule table.
#include <algorithm>
#include <cstdint>
#ifdef _MSC_VER
#include <intrin.h>
#endif
#include <new>
#include <thread>
#include <vector>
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
struct Pair {W count,minimum;};
struct SplitResult {W count,minimum; U a,b;};
struct Lists {W seeds[2][1024]; U lengths[2];};
struct Plan {
    std::vector<unsigned char> rows;
    std::vector<unsigned char> ternary;
#ifdef __CUDACC__
    unsigned char *device=nullptr;
    Pair *results=nullptr;
    Lists *lists=nullptr;
    unsigned char *device_ternary=nullptr;
#endif
};
struct Query {W on,free,shape; unsigned w,h,p,dx,dy,statorless;};

HD static W deposit(W value,W mask) {
    W bits=0;
    while(value) {
        W low=mask&-mask;
        if(value&1)bits|=low;
        mask^=low;value>>=1;
    }
    return bits;
}
HD static unsigned row_at(W state,unsigned y) {return y<8 ? U(state>>(8*y))&255u : 0u;}
HD static unsigned four(const unsigned char *rows,unsigned a,unsigned b,unsigned c) {
    return rows[(a&63)|((b&63)<<6)|((c&63)<<12)];
}
HD static W dilate(W v) {
    W row=v|((v&0x7f7f7f7f7f7f7f7full)<<1)|((v&0xfefefefefefefefeull)>>1);
    return row|(row<<8)|(row>>8);
}
struct Projection {W cells,known1,known2; U size;};
HD static W inside(const unsigned char *rows,Query q,W seed) {
    W next=0;
    U mask=(1u<<q.w)-1, a=0,b=row_at(seed,0)<<1;
    for(U y=0;y<q.h;++y) {
        U c=row_at(seed,y+1)<<1;
        U updated=four(rows,a,b,c)|(four(rows,a>>4,b>>4,c>>4)<<4);
        next|=W(updated&mask)<<(8*y);
        a=b;b=c;
    }
    return next;
}
HD static bool compatible(const unsigned char *rows,Query q,Projection half,W seed) {
    W first=inside(rows,q,seed);
    if(q.p==1)return ((seed^first)&half.known1)==0;
    if(q.statorless && (first&seed&half.known1))return false;
    return ((seed^inside(rows,q,first))&half.known2)==0;
}
struct TernaryState {W live,unknown;};
HD static U triple(U live,U unk) {
    // Form the base-3 address of three disjoint live and unknown bits.
    U a=(live&1)+2*(unk&1);
    U b=((live>>1)&1)+(unk&2);
    U c=((live>>2)&1)+((unk>>1)&2);
    return a+3*b+9*c;
}
HD static TernaryState ternary_step(const unsigned char *table,Query q,TernaryState state) {
    TernaryState out={0,0};
    for(U y=0;y<8;++y){
        U al=row_at(state.live,y-1)<<1,bl=row_at(state.live,y)<<1,cl=row_at(state.live,y+1)<<1;
        U au=row_at(state.unknown,y-1)<<1,bu=row_at(state.unknown,y)<<1,cu=row_at(state.unknown,y+1)<<1;
        if(!(al|bl|cl|au|bu|cu))continue;
        U live=0,unknown=0;
        for(U x=0;x<8;++x){
            U key=triple(al>>x,au>>x)+27*triple(bl>>x,bu>>x)+729*triple(cl>>x,cu>>x);
            U trit=table[key];
            live|=(trit&1)<<x;unknown|=(trit>>1)<<x;
        }
        out.live|=W(live)<<(8*y);out.unknown|=W(unknown)<<(8*y);
    }
    return out;
}
HD static bool ternary_compatible(const unsigned char *table,Query q,Projection h,W seed){
    W missing=q.free^h.cells;
    TernaryState phase=ternary_step(table,q,{seed,missing});
    if((phase.live&~q.shape) || (q.statorless && (phase.live&seed)))return false;
    if(q.p==2){
        phase.unknown&=q.shape;
        phase=ternary_step(table,q,phase);
        if(phase.live&~q.shape)return false;
    }
    return !((phase.live^seed)&q.shape&~(phase.unknown|missing));
}
HD static bool matches(const unsigned char *rows,Query q,W seed) {
    if(!seed)return false;
    W target=seed;
    if(q.dx==1){if(seed&0x8080808080808080ull)return false;target<<=1;}
    if(q.dx==2){if(seed&0x0101010101010101ull)return false;target>>=1;}
    if(q.dy==1){if(target>>56)return false;target<<=8;}
    if(q.dy==2){if(target&255)return false;target>>=8;}
    if(target&~q.shape)return false;
    W state=seed,common=seed;
    for(U t=1;t<=q.p;++t) {
        W next=0;
        U a=0,b=0,c=row_at(state,0)<<2, mask=(1u<<q.w)-1;
        // Output bit 0 is the halo cell at x=-1. Bits 1..w are in the box.
        for(U y=0;y<q.h+2;++y) {
            U out=four(rows,a,b,c) | (four(rows,a>>4,b>>4,c>>4)<<4) |
                (four(rows,a>>8,b>>8,c>>8)<<8);
            if(out & ~((y && y<=q.h) ? mask<<1 : 0u))return false;
            if(y && y<=q.h)next|=W(out>>1)<<(8*(y-1));
            a=b;b=c;c=row_at(state,y+1)<<2;
        }
        if(!next || (t<q.p && !q.dx && !q.dy && next==seed))return false;
        state=next;common&=next;
    }
    return state==target && (!q.statorless || !common);
}
HD static void add(Pair &out,W seed) {
    ++out.count;
    if(seed<out.minimum)out.minimum=seed;
}
#ifdef __CUDACC__
__global__ void project_kernel(const unsigned char *rows,const unsigned char *ternary,Query q,Projection a,Projection b,Lists *lists) {
    unsigned side=blockIdx.y;
    Projection half=side ? b : a;
    for(unsigned base=blockIdx.x*blockDim.x;base<half.size;base+=blockDim.x*gridDim.x) {
        unsigned id=base+threadIdx.x;
        W seed=q.on|deposit(id,half.cells);
        bool keep=id<half.size && (ternary ? ternary_compatible(ternary,q,half,seed) : compatible(rows,q,half,seed));
        U mask=__ballot_sync(~0u,keep), lane=threadIdx.x&31;
        if(mask){
            U start=0;
            if(!lane)start=atomicAdd(&lists->lengths[side],__popc(mask));
            start=__shfl_sync(~0u,start,0);
            if(keep)lists->seeds[side][start+__popc(mask&((1u<<lane)-1))]=seed;
        }
    }
}
__global__ void product_kernel(const unsigned char *rows,Query q,const Lists *lists,Pair *out) {
    U na=lists->lengths[0],nb=lists->lengths[1];
    Pair local={0,~W(0)};
    for(U i=threadIdx.x+blockIdx.x*blockDim.x;i<na*nb;i+=gridDim.x*blockDim.x) {
        W seed=lists->seeds[0][i/nb]|lists->seeds[1][i%nb];
        if(matches(rows,q,seed))add(local,seed);
    }
    for(int s=16;s;s/=2){
        W alt=__shfl_down_sync(~0u,local.minimum,s);
        if(alt<local.minimum)local.minimum=alt;
        local.count+=__shfl_down_sync(~0u,local.count,s);
    }
    if(!(threadIdx.x&31) && local.count){
        atomicAdd(&out->count,local.count);atomicMin(&out->minimum,local.minimum);
    }
}
__global__ void query_kernel(const unsigned char *rows,Query q,W first,U size,Pair *out) {
    U i=blockIdx.x*blockDim.x+threadIdx.x;
    W seed=0;
    if(i<size){seed=q.on|deposit(first+i,q.free);if(!matches(rows,q,seed))seed=0;}
    W minimum=seed ? seed : ~W(0);
    U count=seed!=0;
    for(int s=16;s;s/=2){
        W alt=__shfl_down_sync(0xffffffff,minimum,s);
        if(alt<minimum)minimum=alt;
        count+=__shfl_down_sync(0xffffffff,count,s);
    }
    if(!(threadIdx.x&31) && count){
        atomicAdd(&out->count,W(count));atomicMin(&out->minimum,minimum);
    }
}
#endif
API void pipe_free(Plan *p) {
    if(!p)return;
#ifdef __CUDACC__
    cudaFree(p->device_ternary);cudaFree(p->lists);cudaFree(p->results);cudaFree(p->device);
#endif
    delete p;
}
static void init_rows(Plan &p,const unsigned char *table){
    p.rows.resize(1u<<18);
    for(U i=0;i<p.rows.size();++i){
        U value=0;
        for(U x=0;x<4;x++){
            U v=i>>x,key=(v&7)|((v>>3)&56)|((v>>6)&448);
            value|=table[key]<<x;
        }
        p.rows[i]=static_cast<unsigned char>(value);
    }
}
API Plan *pipe_open(const unsigned char *table) {
    if(!table || table[0])return nullptr;
    Plan *p=new(std::nothrow) Plan;
    if(!p)return nullptr;
    try {init_rows(*p,table);} catch(...) {delete p;return nullptr;}
#ifdef __CUDACC__
    if(cudaMalloc(&p->device,p->rows.size())!=cudaSuccess || cudaMalloc(&p->results,sizeof(SplitResult))!=cudaSuccess ||
       cudaMemcpy(p->device,p->rows.data(),p->rows.size(),cudaMemcpyHostToDevice)!=cudaSuccess) {
        pipe_free(p);return nullptr;
    }
#endif
    return p;
}
API int ternary_init(Plan *p,const unsigned char *table){
    if(!p || !table)return -1;
    try{p->ternary.assign(table,table+19683);}catch(...){return -1;}
#ifdef __CUDACC__
    if(!p->device_ternary && cudaMalloc(&p->device_ternary,19683)!=cudaSuccess)return -2;
    if(cudaMemcpy(p->device_ternary,table,19683,cudaMemcpyHostToDevice)!=cudaSuccess)return -2;
#endif
    return 0;
}
static bool split_projections(Query q,W mask,Projection (&h)[2]){
    for(U s=0;s<2;++s){
        W cells=s ? q.free^mask : mask;
        U bits=0;for(W v=cells;v;v&=v-1)++bits;
        if(bits>10)return false;
        W unknown=dilate(q.free^cells)&q.shape;
        h[s]={cells,q.shape&~unknown,q.shape&~dilate(unknown),1u<<bits};
    }
    return true;
}
static int search_halves(Plan *p,U mode,W on,W off,W mask,U workers,SplitResult *out,bool ternary) {
    if(!p || !out || !workers || workers>64 || (mode>>12))return -1;
    Query q={on,0,0,mode&15,(mode>>4)&15,(mode>>8)&7,0,0,(mode>>11)&1};
    if(!q.w || q.w>8 || !q.h || q.h>8 || (q.p!=1 && q.p!=2) ||
       (q.statorless && q.p!=2) || (on&off))return -1;
    for(U y=0;y<q.h;++y)q.shape|=W((1u<<q.w)-1)<<(8*y);
    q.free=q.shape&~(on|off);
    if(((on|off)&~q.shape) || (mask&~q.free))return -1;
    Projection h[2];
    if(!split_projections(q,mask,h))return -1;
#ifdef __CUDACC__
    if(!p->lists && cudaMalloc(&p->lists,sizeof(Lists))!=cudaSuccess)return -2;
    if(cudaMemset(p->lists->lengths,0,2*sizeof(U))!=cudaSuccess ||
       cudaMemset(&p->results->count,0,sizeof(W))!=cudaSuccess ||
       cudaMemset(&p->results->minimum,255,sizeof(W))!=cudaSuccess)return -2;
    dim3 project_grid((std::max(h[0].size,h[1].size)+31)/32,2);
    project_kernel<<<project_grid,32>>>(p->device,ternary ? p->device_ternary : nullptr,q,h[0],h[1],p->lists);
    if(cudaGetLastError()!=cudaSuccess)return -2;
    U blocks=std::min(256u,(h[0].size*h[1].size+127)/128);
    product_kernel<<<blocks,128>>>(p->device,q,p->lists,p->results);
    if(cudaGetLastError()!=cudaSuccess ||
       cudaMemcpyAsync(reinterpret_cast<unsigned char*>(p->results)+sizeof(Pair),
                       p->lists->lengths,2*sizeof(U),cudaMemcpyDeviceToDevice)!=cudaSuccess ||
       cudaMemcpy(out,p->results,sizeof(SplitResult),cudaMemcpyDeviceToHost)!=cudaSuccess)return -2;
#else
    Pair result={0,~W(0)};
    Lists lists;
    for(U s=0;s<2;++s){
        U n=0; W subset=0;
        for(U i=0;i<h[s].size;++i){
            W seed=q.on|subset;
            bool ok=ternary ? ternary_compatible(p->ternary.data(),q,h[s],seed) : compatible(p->rows.data(),q,h[s],seed);
            if(ok)lists.seeds[s][n++]=seed;
            subset=(subset-h[s].cells)&h[s].cells;
        }
        lists.lengths[s]=n;
    }
    out->a=lists.lengths[0];out->b=lists.lengths[1];
    U pairs=out->a*out->b;
    if(pairs){
        workers=std::min(workers,(pairs+2047)/2048);
        std::vector<Pair> parts(workers,result);
        auto run=[&](U worker){
            Pair part={0,~W(0)};
            U lo=pairs*worker/workers,hi=pairs*(worker+1)/workers;
            U al=lo/out->b,bl=lo%out->b;
            for(U i=lo;i<hi;++i){
                W seed=lists.seeds[0][al]|lists.seeds[1][bl];
                if(matches(p->rows.data(),q,seed))add(part,seed);
                if(++bl==out->b){bl=0;++al;}
            }
            parts[worker]=part;
        };
        std::vector<std::thread> threads;
        try {for(U i=1;i<workers;++i)threads.emplace_back(run,i);}
        catch(...){for(auto &t:threads)t.join();return -2;}
        run(0);for(auto &t:threads)t.join();
        for(auto v:parts){result.count+=v.count;result.minimum=std::min(result.minimum,v.minimum);}
    }
    out->count=result.count;out->minimum=result.minimum;
#endif
    if(!out->count)out->minimum=0;
    return 0;
}
API int split_search(Plan *p,U mode,W on,W off,W mask,U workers,SplitResult *out) {
    return search_halves(p,mode,on,off,mask,workers,out,false);
}
API int ternary_search(Plan *p,U mode,W on,W off,W mask,U workers,SplitResult *out) {
    if(!p || p->ternary.empty())return -1;
    return search_halves(p,mode,on,off,mask,workers,out,true);
}
API int pipe_range(Plan *p,U mode,W on,W off,W first,U size,U workers,Pair *out) {
    if(!p || !out || !size || size>0x1000000 || !workers || workers>64)return -1;
    Query q={on,0,0,mode&15,(mode>>4)&15,(mode>>8)&7,(mode>>12)&3,(mode>>14)&3,(mode>>11)&1};
    if(!q.w || q.w>8 || !q.h || q.h>8 || !q.p || q.p>6 || q.dx>2 || q.dy>2 ||
       (q.statorless && (q.dx || q.dy || q.p==1)) || (on&off) || (mode>>16))return -1;
    for(U y=0;y<q.h;y++)q.shape|=W((1u<<q.w)-1)<<(8*y);
    if((on|off)&~q.shape)return -1;
    q.free=q.shape&~(on|off);
    W end=first+size-1;
    U bits=0;for(W v=q.free;v;v&=v-1)++bits;
    if(end<first || (bits<64 && (end>>bits)))return -1;
    *out={0,~W(0)};
#ifdef __CUDACC__
    if(cudaMemset(&p->results->count,0,sizeof(W))!=cudaSuccess ||
       cudaMemset(&p->results->minimum,255,sizeof(W))!=cudaSuccess)return -2;
    query_kernel<<<(size+127)/128,128>>>(p->device,q,first,size,p->results);
    if(cudaGetLastError()!=cudaSuccess || cudaMemcpy(out,p->results,sizeof(Pair),cudaMemcpyDeviceToHost)!=cudaSuccess)return -2;
#else
    workers=std::min(workers,(size+2047)/2048);
    std::vector<Pair> parts(workers,{0,~W(0)});
    auto run=[&](U worker){
        W lo=W(size)*worker/workers,hi=W(size)*(worker+1)/workers;
        W s=deposit(first+lo,q.free);
        for(W i=lo;i<hi;++i){
            W seed=on|s;
            if(matches(p->rows.data(),q,seed))add(parts[worker],seed);
            s=(s-q.free)&q.free;
        }
    };
    std::vector<std::thread> threads;
    try {for(U i=1;i<workers;i++)threads.emplace_back(run,i);}
    catch(...) {for(auto &t:threads)t.join();return -2;}
    run(0);for(auto &t:threads)t.join();
    for(const Pair v:parts){out->count+=v.count;out->minimum=std::min(v.minimum,out->minimum);}
#endif
    if(!out->count)out->minimum=0;
    return 0;
}

#include "orbit_cubes.h"
