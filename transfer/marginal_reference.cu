// Same four-bank marginal and parallel low row bits as the FPGA.
#include <cstdint>
#include <cstring>
#include <new>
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
struct Plan {
    U row,n;
#ifdef __CUDACC__
    W *table=nullptr,*out=nullptr,*hostout=nullptr;
    U *input=nullptr,*hostin=nullptr;
    cudaGraph_t graph=nullptr;
    cudaGraphExec_t exec=nullptr;
    cudaStream_t stream=nullptr;
#else
    std::vector<W> table;
#endif
};
HD static U high_bits(U q) {return ((q>>11)<<7) | ((q&255)>>1);}
HD static U low_bits(U q) {return ((q>>9)&2) | (q&1);}
HD static W lookup(const W *table,U row,U on,U off) {
    U base=high_bits(on),free=high_bits((row|(row<<10)) & ~(on|off));
    U low_on=low_bits(on),low_off=low_bits(off);
    W sum=0;
    U subset=0;
    do {
        const W *v=table+((base|subset)<<2);
        for(U i=0;i<4;++i)
            if((i&low_on)==low_on && !(i&low_off)) sum+=v[i];
        subset=(subset-free)&free;
    } while(subset);
    return sum;
}
#ifdef __CUDACC__
__global__ void select_masks(const W *table,U row,const U *masks,W *out,U n) {
    U i=(blockIdx.x*blockDim.x+threadIdx.x)>>5;
    if(i>=n)return;
    U on=masks[2*i],off=masks[2*i+1],lane=threadIdx.x&31;
    U available=(row|(row<<10)) & ~(on|off);
    U free=high_bits(available);
    // Give each lane one of the first five free-bit choices; each enumerates
    // its own disjoint remainder. All lanes participate in the final reduction.
    U base=high_bits(on),choice=1;
    for(;choice<32 && free;choice<<=1) {
        U bit=free&-free;
        if(lane&choice)base|=bit;
        free^=bit;
    }
    W sum=0;
    if(lane<choice) {
        U required=low_bits(on),excluded=low_bits(off),subset=0;
        do {
            const W *v=table+((base|subset)<<2);
            for(U k=0;k<4;++k)if((k&required)==required && !(k&excluded))sum+=v[k];
            subset=(subset-free)&free;
        } while(subset);
    }
    for(int shift=16;shift;shift>>=1)sum+=__shfl_down_sync(0xffffffffu,sum,shift);
    if(!lane)out[i]=sum;
}
#endif
API void marginal_free(Plan *p) {
    if(!p)return;
#ifdef __CUDACC__
    if(p->exec)cudaGraphExecDestroy(p->exec);
    if(p->graph)cudaGraphDestroy(p->graph);
    if(p->stream)cudaStreamDestroy(p->stream);
    cudaFree(p->table);cudaFree(p->input);cudaFree(p->out);
    if(p->hostin)cudaFreeHost(p->hostin);
    if(p->hostout)cudaFreeHost(p->hostout);
#endif
    delete p;
}
API Plan *marginal_open(U row,U n,const W *table) {
    if(n==0 || n>128)return nullptr;
    Plan *p=new(std::nothrow) Plan{};
    if(!p)return nullptr;
    p->row=row;p->n=n;
#ifdef __CUDACC__
#define TRY(x) if((x)!=cudaSuccess){marginal_free(p);return nullptr;}
    TRY(cudaMalloc(&p->table,65536*sizeof(W)))
    TRY(cudaMemcpy(p->table,table,65536*sizeof(W),cudaMemcpyHostToDevice))
    TRY(cudaMalloc(&p->input,2*n*sizeof(U)))
    TRY(cudaMalloc(&p->out,n*sizeof(W)))
    TRY(cudaMallocHost(&p->hostin,2*n*sizeof(U)))
    TRY(cudaMallocHost(&p->hostout,n*sizeof(W)))
    TRY(cudaStreamCreateWithFlags(&p->stream,cudaStreamNonBlocking))
    TRY(cudaStreamBeginCapture(p->stream,cudaStreamCaptureModeThreadLocal))
    TRY(cudaMemcpyAsync(p->input,p->hostin,2*n*sizeof(U),cudaMemcpyHostToDevice,p->stream))
    select_masks<<<(n+3)/4,128,0,p->stream>>>(p->table,row,p->input,p->out,n);
    TRY(cudaMemcpyAsync(p->hostout,p->out,n*sizeof(W),cudaMemcpyDeviceToHost,p->stream))
    TRY(cudaStreamEndCapture(p->stream,&p->graph))
    TRY(cudaGraphInstantiateWithFlags(&p->exec,p->graph,0))
#else
    p->table.assign(table,table+65536);
#endif
    return p;
}
API int marginal_run(Plan *p,const U *masks,W *out) {
    U allowed=p->row | (p->row<<10);
    for(U i=0;i<p->n;++i) if((masks[2*i]&masks[2*i+1]) || ((masks[2*i]|masks[2*i+1])&~allowed))return -4;
#ifdef __CUDACC__
    std::memcpy(p->hostin,masks,2*p->n*sizeof(U));
    if(cudaGraphLaunch(p->exec,p->stream)!=cudaSuccess || cudaStreamSynchronize(p->stream)!=cudaSuccess)return -1;
    std::memcpy(out,p->hostout,p->n*sizeof(W));
#else
    for(U i=0;i<p->n;++i) out[i]=lookup(p->table.data(),p->row,masks[2*i],masks[2*i+1]);
#endif
    return 0;
}
