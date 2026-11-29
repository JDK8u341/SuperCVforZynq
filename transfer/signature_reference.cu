// Same symbolic signatures as the PL. Rules and results cross the host boundary on each launch.
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <vector>
#ifdef __CUDACC__
#include <cuda_runtime.h>
#endif
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif
using U=uint32_t;
using W=unsigned long long;
struct Plan {
    U n,records,range[6];
#ifdef __CUDACC__
    U *q=nullptr,*out=nullptr,*hostq=nullptr,*hostout=nullptr,*bounds=nullptr;
    W *data=nullptr;
    cudaStream_t stream=nullptr;
    cudaGraph_t graph=nullptr;
    cudaGraphExec_t exec=nullptr;
#else
    std::vector<W> data;
#endif
};
#ifdef __CUDACC__
__global__ void count(const W *data,U stride,const U *queries,const U *ranges,U *answers) {
    const U *q=queries+5*blockIdx.y;
    W x=q[0]|(W(q[1])<<32), y=q[2]|(W(q[3])<<32);
    U mode=q[4]&3,base=ranges[mode*2],end=base+ranges[mode*2+1];
    U i=base+blockIdx.x*blockDim.x+threadIdx.x;
    if(base+blockIdx.x*blockDim.x>=end) return;
    U v=0;
    if(i<end) {
        W bad=(data[i]&x)|(data[i+stride]&y)|(data[i+2*stride]&~x)|(data[i+3*stride]&~y);
        U weights=U(data[i+4*stride]);
        v=bad ? 0 : (q[4]&4 ? weights>>16 : weights&65535);
    }
    for(int d=16;d;d/=2) v+=__shfl_down_sync(0xffffffff,v,d);
    if(!(threadIdx.x&31)) atomicAdd(answers+blockIdx.y,v);
}
#endif
API void sig_free(Plan *p) {
    if(!p) return;
#ifdef __CUDACC__
    if(p->exec) cudaGraphExecDestroy(p->exec);
    if(p->graph) cudaGraphDestroy(p->graph);
    if(p->stream) cudaStreamDestroy(p->stream);
    if(p->hostq) cudaFreeHost(p->hostq);
    if(p->hostout) cudaFreeHost(p->hostout);
    cudaFree(p->q);cudaFree(p->out);cudaFree(p->data);cudaFree(p->bounds);
#endif
    delete p;
}
API Plan *sig_open(U n,U records,const W *data,const U *ranges,U max_entries) {
    auto p=new Plan{};
    p->n=n;p->records=records;std::copy(ranges,ranges+6,p->range);
#ifdef __CUDACC__
#define TRY(x) if((x)!=cudaSuccess){sig_free(p);return nullptr;}
    TRY(cudaMalloc(&p->data,records*5*sizeof(W)))
    TRY(cudaMalloc(&p->bounds,6*sizeof(U)))
    TRY(cudaMemcpy(p->data,data,records*5*sizeof(W),cudaMemcpyHostToDevice))
    TRY(cudaMemcpy(p->bounds,ranges,6*sizeof(U),cudaMemcpyHostToDevice))
    TRY(cudaMalloc(&p->q,n*5*sizeof(U)))
    TRY(cudaMalloc(&p->out,n*sizeof(U)))
    TRY(cudaMallocHost(&p->hostq,n*5*sizeof(U)))
    TRY(cudaMallocHost(&p->hostout,n*sizeof(U)))
    TRY(cudaStreamCreateWithFlags(&p->stream,cudaStreamNonBlocking))
    TRY(cudaStreamBeginCapture(p->stream,cudaStreamCaptureModeThreadLocal))
    TRY(cudaMemcpyAsync(p->q,p->hostq,n*5*sizeof(U),cudaMemcpyHostToDevice,p->stream))
    TRY(cudaMemsetAsync(p->out,0,n*sizeof(U),p->stream))
    count<<<dim3((max_entries+127)/128,n),128,0,p->stream>>>(p->data,records,p->q,p->bounds,p->out);
    TRY(cudaMemcpyAsync(p->hostout,p->out,n*sizeof(U),cudaMemcpyDeviceToHost,p->stream))
    TRY(cudaStreamEndCapture(p->stream,&p->graph))
    TRY(cudaGraphInstantiateWithFlags(&p->exec,p->graph,0))
#else
    p->data.assign(data,data+records*5);
#endif
    return p;
}
API int sig_run(Plan *p,const U *queries,U *answers) {
#ifdef __CUDACC__
    std::memcpy(p->hostq,queries,p->n*5*sizeof(U));
    if(cudaGraphLaunch(p->exec,p->stream)!=cudaSuccess || cudaStreamSynchronize(p->stream)!=cudaSuccess)
        return -1;
    std::memcpy(answers,p->hostout,p->n*sizeof(U));
#else
    const W *a=p->data.data(),*b=a+p->records,*c=b+p->records,*d=c+p->records,*weight=d+p->records;
    for(U k=0;k<p->n;++k) {
        const U *q=queries+5*k;
        W x=q[0]|(W(q[1])<<32),y=q[2]|(W(q[3])<<32);
        U m=q[4]&3, begin=p->range[2*m],end=begin+p->range[2*m+1],sum=0;
        U shift=q[4]&4 ? 16 : 0;
        for(U i=begin;i<end;++i) {
            W bad=(a[i]&x)|(b[i]&y)|(c[i]&~x)|(d[i]&~y);
            if(!bad) sum+=(weight[i]>>shift)&65535;
        }
        answers[k]=sum;
    }
#endif
    return 0;
}
