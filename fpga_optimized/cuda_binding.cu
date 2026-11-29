// In-process binding of the existing desktop P4 baseline, using its unmodified kernels.
#define LIFE_CUDA_KERNELS_ONLY
#include "../bench/desktop/cuda/search.cu"
#include "cuda_quotient.cuh"

#ifdef _WIN32
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C"
#endif

EXPORT int p4_gpu_open(U64 **state) {
    cudaError_t rc=cudaSetDevice(0);
    if(rc!=cudaSuccess) return rc;
    unsigned choose[26][6]={};
    for(unsigned n=0;n<=25;++n) {
        choose[n][0]=1;
        for(unsigned k=1;n && k<=5;++k)
            choose[n][k]=choose[n-1][k-1]+choose[n-1][k];
    }
    rc=cudaMemcpyToSymbol(binomial,choose,sizeof choose);
    if(rc!=cudaSuccess) return rc;
    rc=init_quotient();
    if(rc!=cudaSuccess) return rc;
    return cudaMalloc(state,2*sizeof(U64));
}

static int execute(U64 *state,unsigned count,unsigned pop,U64 *host,double *native,bool quotient) {
    if(!((count==(1u<<20) && pop==0)||(count==(1u<<25) && pop==5))) return cudaErrorInvalidValue;
    unsigned total=pop?25*24*23*22*21/(5*4*3*2):count;
    unsigned blocks=(((total+1)/2)+15)/16;
    auto start=std::chrono::steady_clock::now();
    cudaError_t rc=cudaMemset(state,0,2*sizeof(U64));
    if(rc!=cudaSuccess) return rc;
    if(quotient && pop) quotient_four<true><<<sparse_grid,256>>>(state);
    else if(quotient) quotient_four<false><<<dim3(128,76),256>>>(state);
    else if(pop) four_steps<true><<<blocks,256>>>(total,state);
    else four_steps<false><<<blocks,256>>>(total,state);
    rc=cudaGetLastError();
    if(rc!=cudaSuccess) return rc;
    rc=cudaMemcpy(host,state,2*sizeof(U64),cudaMemcpyDeviceToHost);
    *native=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
    return rc;
}

EXPORT int p4_gpu_run(U64 *s,unsigned n,unsigned p,U64 *out,double *seconds) {
    return execute(s,n,p,out,seconds,false);
}
EXPORT int p4_gpu_quotient(U64 *s,unsigned n,unsigned p,U64 *out,double *seconds) {
    return execute(s,n,p,out,seconds,true);
}

EXPORT int p4_gpu_close(U64 *state) {return cudaFree(state);}

EXPORT int precursor_gpu_open(U64 **state) {
    cudaError_t rc=cudaSetDevice(0);
    if(rc!=cudaSuccess) return rc;
    rc=load_d4_geometry();
    if(rc!=cudaSuccess) return rc;
    return cudaMalloc(state,2*sizeof(U64));
}

EXPORT int precursor_gpu_count(U64 *state,unsigned count,unsigned horizon,U64 *out) {
    if(!count || count>(1u<<25) || horizon>65535) return cudaErrorInvalidValue;
    cudaError_t rc=cudaMemset(state,0,2*sizeof(U64));
    if(rc!=cudaSuccess) return rc;
    for(unsigned first=0;first<(43u<<17);first+=1u<<17) {
        unsigned end=first+(1u<<17);
        blinker_d4<<<(end-first)/16,256>>>(first,end,state,count,horizon);
        rc=cudaGetLastError();
        if(rc!=cudaSuccess) return rc;
    }
    return cudaMemcpy(out,state,2*sizeof(U64),cudaMemcpyDeviceToHost);
}

struct GraphState {
    cudaStream_t stream = nullptr;
    cudaGraphExec_t exec = nullptr;
    cudaGraph_t graph = nullptr;
    U64 *pinned = nullptr;
    unsigned *seeds = nullptr;
};
EXPORT void p4_gpu_graph_close(GraphState *g) {
    if(!g) return;
    if(g->exec) cudaGraphExecDestroy(g->exec);
    if(g->graph) cudaGraphDestroy(g->graph);
    if(g->stream) cudaStreamDestroy(g->stream);
    if(g->pinned) cudaFreeHost(g->pinned);
    if(g->seeds) cudaFree(g->seeds);
    delete g;
}

static int prepare_graph(U64 *d,unsigned n,unsigned pop,int quotient,GraphState **out,
                         const unsigned *seeds,unsigned survivors) {
    if(!((n==(1u<<20) && pop==0)||(n==(1u<<25) && (pop==5 || (seeds && pop==0)))))
        return cudaErrorInvalidValue;
    GraphState *g=new GraphState;
    cudaError_t rc=cudaStreamCreateWithFlags(&g->stream,cudaStreamNonBlocking);
    if(rc==cudaSuccess && seeds) rc=cudaMalloc(&g->seeds,survivors*sizeof(unsigned));
    if(rc==cudaSuccess && seeds) rc=cudaMemcpy(g->seeds,seeds,survivors*sizeof(unsigned),cudaMemcpyHostToDevice);
    if(rc==cudaSuccess) rc=cudaMallocHost(&g->pinned,2*sizeof(U64));
    if(rc==cudaSuccess) rc=cudaStreamBeginCapture(g->stream,cudaStreamCaptureModeGlobal);
    if(rc==cudaSuccess) {
        rc=cudaMemsetAsync(d,0,2*sizeof(U64),g->stream);
        if(rc==cudaSuccess) {
            unsigned total=pop?25*24*23*22*21/(5*4*3*2):n;
            unsigned blocks=((total+1)/2+15)/16;
            if(seeds) four_steps<false,true><<<(survivors+31)/32,256,0,g->stream>>>(survivors,d,g->seeds);
            else if(quotient && pop) quotient_four<true><<<sparse_grid,256,0,g->stream>>>(d);
            else if(quotient) quotient_four<false><<<dim3(128,76),256,0,g->stream>>>(d);
            else if(pop) four_steps<true><<<blocks,256,0,g->stream>>>(total,d);
            else four_steps<false><<<blocks,256,0,g->stream>>>(total,d);
            rc=cudaGetLastError();
        }
        if(rc==cudaSuccess) rc=cudaMemcpyAsync(g->pinned,d,2*sizeof(U64),cudaMemcpyDeviceToHost,g->stream);
        cudaError_t ended=cudaStreamEndCapture(g->stream,&g->graph);
        if(rc==cudaSuccess) rc=ended;
    }
    if(rc==cudaSuccess) rc=cudaGraphInstantiateWithFlags(&g->exec,g->graph,0);
    if(rc==cudaSuccess) rc=cudaGraphUpload(g->exec,g->stream);
    if(rc==cudaSuccess) rc=cudaStreamSynchronize(g->stream);
    if(rc!=cudaSuccess) {p4_gpu_graph_close(g);return rc;}
    *out=g;
    return cudaSuccess;
}
EXPORT int p4_gpu_graph_prepare(U64 *d,unsigned n,unsigned pop,int quotient,GraphState **out) {
    return prepare_graph(d,n,pop,quotient,out,nullptr,0);
}
EXPORT int p4_gpu_sieve_graph_prepare(U64 *d,unsigned n,unsigned pop,const unsigned *seeds,
                                      unsigned survivors,GraphState **out) {
    if(!seeds || !survivors || survivors>n) return cudaErrorInvalidValue;
    return prepare_graph(d,n,pop,0,out,seeds,survivors);
}

EXPORT int p4_gpu_graph_run(GraphState *g,U64 *host,double *native) {
    auto start=std::chrono::steady_clock::now();
    cudaError_t rc=cudaGraphLaunch(g->exec,g->stream);
    if(rc==cudaSuccess) rc=cudaStreamSynchronize(g->stream);
    if(rc==cudaSuccess) {host[0]=g->pinned[0];host[1]=g->pinned[1];}
    *native=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
    return rc;
}
