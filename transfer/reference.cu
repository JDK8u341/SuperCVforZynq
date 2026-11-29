// Same minimized graph and midpoint join on a native CPU or CUDA Graph.
#include <algorithm>
#include <cstdint>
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
using Count=unsigned long long;
struct Plan {
    int n,pairs,height;
    std::vector<U> sizes,offsets;
#ifdef __CUDACC__
    U *dev=nullptr;
    Count *result=nullptr,*host=nullptr;
    cudaStream_t stream=nullptr;
    cudaGraph_t graph=nullptr;
    cudaGraphExec_t exec=nullptr;
#else
    std::vector<U> row,col,reflect,a,b;
#endif
};
#ifdef __CUDACC__
__global__ void iterate(const U *row,const U *col,const U *src,U *dst,int n,bool first) {
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i>=n) return;
    U sum=0;
    for(U j=row[i];j<row[i+1];++j) {
        U e=col[j], k=e&32767;
        sum+=(e>>15)*(first ? U(k==0) : src[k]);
    }
    dst[i]=sum;
}
__global__ void fold(const U *pairs,int n,const U *a,const U *b,Count *out) {
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    Count v=i<n ? Count(a[pairs[i]&32767])*b[pairs[i]>>16] : 0;
    for(int s=16;s;s>>=1) v+=__shfl_down_sync(0xffffffffu,v,s);
    if(!(threadIdx.x&31)) atomicAdd(out,v);
}
#endif
API void transfer_free(Plan *p) {
    if(!p) return;
#ifdef __CUDACC__
    if(p->exec) cudaGraphExecDestroy(p->exec);
    if(p->graph) cudaGraphDestroy(p->graph);
    if(p->stream) cudaStreamDestroy(p->stream);
    if(p->host) cudaFreeHost(p->host);
    if(p->result) cudaFree(p->result);
    if(p->dev) cudaFree(p->dev);
#endif
    delete p;
}
API Plan *transfer_open_layers(int n,int entries,int pairs,int height,const U *row,const U *col,const U *reflect,
                               const U *sizes,const U *offsets,int row_words) {
    auto p=new Plan{};
    p->n=n; p->pairs=pairs; p->height=height;
    const int depth=(height+3)/2;
    p->sizes.assign(sizes,sizes+depth);p->offsets.assign(offsets,offsets+depth);
#ifdef __CUDACC__
#define TRY(x) if((x)!=cudaSuccess) {transfer_free(p); return nullptr;}
    TRY(cudaMalloc(&p->dev,sizeof(U)*(row_words+entries+pairs+2*n)))
    TRY(cudaMalloc(&p->result,sizeof(Count)))
    TRY(cudaMallocHost(&p->host,sizeof(Count)))
    TRY(cudaStreamCreateWithFlags(&p->stream,cudaStreamNonBlocking))
    U *drow=p->dev,*dcol=drow+row_words,*dr=dcol+entries,*a=dr+pairs,*b=a+n;
    TRY(cudaMemcpy(drow,row,sizeof(U)*row_words,cudaMemcpyHostToDevice))
    TRY(cudaMemcpy(dcol,col,sizeof(U)*entries,cudaMemcpyHostToDevice))
    TRY(cudaMemcpy(dr,reflect,sizeof(U)*pairs,cudaMemcpyHostToDevice))
    TRY(cudaStreamBeginCapture(p->stream,cudaStreamCaptureModeThreadLocal))
    for(int k=0;k<(height+3)/2;++k) {
        if(sizes[k]) iterate<<<(sizes[k]+127)/128,128,0,p->stream>>>(drow+offsets[k],dcol,a,b,sizes[k],k==0);
        std::swap(a,b);
    }
    TRY(cudaMemsetAsync(p->result,0,sizeof(Count),p->stream))
    if(pairs) fold<<<(pairs+127)/128,128,0,p->stream>>>(dr,pairs,a,(height&1)?b:a,p->result);
    TRY(cudaMemcpyAsync(p->host,p->result,sizeof(Count),cudaMemcpyDeviceToHost,p->stream))
    TRY(cudaStreamEndCapture(p->stream,&p->graph))
    TRY(cudaGraphInstantiateWithFlags(&p->exec,p->graph,0))
#else
    p->row.assign(row,row+row_words); p->col.assign(col,col+entries);
    p->reflect.assign(reflect,reflect+pairs);p->a.resize(n);p->b.resize(n);
#endif
    return p;
}
API Plan *transfer_open(int n,int entries,int pairs,int height,const U *row,const U *col,const U *reflect) {
    int depth=(height+3)/2;
    std::vector<U> sizes(depth,n),offsets(depth,0);
    return transfer_open_layers(n,entries,pairs,height,row,col,reflect,sizes.data(),offsets.data(),n+1);
}
API int transfer_run(Plan *p,Count *out) {
#ifdef __CUDACC__
    if(cudaGraphLaunch(p->exec,p->stream)!=cudaSuccess || cudaStreamSynchronize(p->stream)!=cudaSuccess) return -1;
    *out=*p->host;
#else
    auto &a=p->a,&b=p->b;
    for(int k=0;k<(p->height+3)/2;++k) {
        const U *row=p->row.data()+p->offsets[k];
        for(U i=0;i<p->sizes[k];++i) {
            U sum=0;
            for(U j=row[i];j<row[i+1];++j) {
                U e=p->col[j], c=e&32767;
                sum+=(e>>15)*(k ? a[c] : U(c==0));
            }
            b[i]=sum;
        }
        a.swap(b);
    }
    Count v=0;
    auto &other=(p->height&1)?b:a;
    for(U e:p->reflect) v+=Count(a[e&32767])*other[e>>16];
    *out=v;
#endif
    return 0;
}
