// Resident two-row marginal, with prefix sums in both coordinate orders.
#include <cstdint>
#include <cstring>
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
struct Job {
    U w,n;
#ifdef __CUDACC__
    W *prefix=nullptr,*answers=nullptr,*hostout=nullptr;
    U *masks=nullptr,*hostin=nullptr;
    cudaStream_t stream=nullptr;
    cudaGraph_t graph=nullptr;
    cudaGraphExec_t exec=nullptr;
#else
    std::vector<W> prefix;
#endif
};

// Trailing free bits make a contiguous run. Enumerate the remaining free
// bits in the coordinate order that yields fewer prefix-sum differences.
struct Runs { U base,free,length,order; };
HD static Runs ranges(U w,U on,U off) {
    U row=(1u<<w)-1,all=(1u<<(2*w))-1;
    Runs r={0,0,0,0};
    for(U order=0;order<2;++order) {
        U a=order ? ((on&row)<<w)|(on>>10) : ((on>>10)<<w)|(on&row);
        U b=order ? ((off&row)<<w)|(off>>10) : ((off>>10)<<w)|(off&row);
        U fixed=a|b;
        U length=fixed ? fixed&(-fixed) : all+1;
        if(length>r.length) r={a,(all^fixed)&~(length-1),length,order};
    }
    return r;
}
#ifdef __CUDACC__
__global__ void select_runs(const W *prefix,const U *masks,W *out,U w,U n) {
    U k=blockIdx.x*blockDim.x+threadIdx.x;
    if(k>=n)return;
    U on=masks[k*2],off=masks[k*2+1];
    Runs r=ranges(w,on,off);
    const W *a=prefix+r.order*((1u<<(2*w))+1);
    W count=0;U sub=0;
    do {
        U begin=r.base|sub;
        count+=a[begin+r.length]-a[begin];
        sub=(sub-r.free)&r.free;
    } while(sub);
    out[k]=count-(on==0);
}
#endif
API void seam_free(Job *j) {
    if(!j)return;
#ifdef __CUDACC__
    if(j->exec)cudaGraphExecDestroy(j->exec);
    if(j->graph)cudaGraphDestroy(j->graph);
    if(j->stream)cudaStreamDestroy(j->stream);
    cudaFree(j->prefix);cudaFree(j->masks);cudaFree(j->answers);
    if(j->hostin)cudaFreeHost(j->hostin);
    if(j->hostout)cudaFreeHost(j->hostout);
#endif
    delete j;
}
API Job *seam_open(U w,U n,const W *prefix) {
    auto j=new Job{};
    j->w=w;j->n=n;
    const U entries=2*((1u<<(2*w))+1);
#ifdef __CUDACC__
#define TRY(call) if((call)!=cudaSuccess){seam_free(j);return nullptr;}
    TRY(cudaMalloc(&j->prefix,entries*sizeof(W)))
    TRY(cudaMemcpy(j->prefix,prefix,entries*sizeof(W),cudaMemcpyHostToDevice))
    TRY(cudaMalloc(&j->masks,n*2*sizeof(U)))
    TRY(cudaMalloc(&j->answers,n*sizeof(W)))
    TRY(cudaMallocHost(&j->hostin,n*2*sizeof(U)))
    TRY(cudaMallocHost(&j->hostout,n*sizeof(W)))
    TRY(cudaStreamCreateWithFlags(&j->stream,cudaStreamNonBlocking))
    TRY(cudaStreamBeginCapture(j->stream,cudaStreamCaptureModeThreadLocal))
    TRY(cudaMemcpyAsync(j->masks,j->hostin,n*2*sizeof(U),cudaMemcpyHostToDevice,j->stream))
    select_runs<<<(n+63)/64,64,0,j->stream>>>(j->prefix,j->masks,j->answers,w,n);
    TRY(cudaMemcpyAsync(j->hostout,j->answers,n*sizeof(W),cudaMemcpyDeviceToHost,j->stream))
    TRY(cudaStreamEndCapture(j->stream,&j->graph))
    TRY(cudaGraphInstantiateWithFlags(&j->exec,j->graph,0))
#else
    j->prefix.assign(prefix,prefix+entries);
#endif
    return j;
}
API int seam_query(Job *j,const U *masks,W *answers) {
#ifdef __CUDACC__
    std::memcpy(j->hostin,masks,2*j->n*sizeof(U));
    if(cudaGraphLaunch(j->exec,j->stream)!=cudaSuccess || cudaStreamSynchronize(j->stream)!=cudaSuccess)return -1;
    std::memcpy(answers,j->hostout,j->n*sizeof(W));
#else
    for(U k=0;k<j->n;++k) {
        U on=masks[2*k],off=masks[2*k+1];
        Runs r=ranges(j->w,on,off);
        const W *a=j->prefix.data()+r.order*((1u<<(2*j->w))+1);
        W count=0;U sub=0;
        do {
            U start=r.base|sub;
            count+=a[start+r.length]-a[start];
            sub=(sub-r.free)&r.free;
        } while(sub);
        answers[k]=count-(on==0);
    }
#endif
    return 0;
}
