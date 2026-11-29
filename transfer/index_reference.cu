// The same 64 initial states per bitmap word as the PL. A desktop plan builds
// its own index from the rule, then takes fresh on/off masks on every call.
#include "frontier_reference.cu"
#include <array>
#include <vector>

struct WitnessPlan {
    std::array<unsigned long long,1024> bits{};
    unsigned shape=0;
#ifndef __CUDACC__
    std::vector<uint16_t> ordered;
#endif
#ifdef __CUDACC__
    W *device=nullptr;
    U *pins=nullptr,*host_pins=nullptr;
    uint16_t *result=nullptr,*host_result=nullptr;
    cudaStream_t stream=nullptr;
    cudaGraphExec_t batch[8]={}; // 1, 2, 4, ..., 128 queries.
#endif
};

HD static inline unsigned smaller_bit(unsigned long long x) {
#ifdef __CUDA_ARCH__
    return __ffsll(x)-1;
#elif defined(_MSC_VER) && !defined(__clang__)
    unsigned n=0;while(!(x&1)){x>>=1;++n;}return n;
#else
    return __builtin_ctzll(x);
#endif
}

HD static inline W low_mask(U on,U off) {
    const W positions[6]={0xaaaaaaaaaaaaaaaaULL,0xccccccccccccccccULL,
        0xf0f0f0f0f0f0f0f0ULL,0xff00ff00ff00ff00ULL,0xffff0000ffff0000ULL,
        0xffffffff00000000ULL};
    W valid=~W(0);
    for(U i=0;i<6;i++){
        if(on&(1u<<i))valid&=positions[i];
        if(off&(1u<<i))valid&=~positions[i];
    }
    return valid;
}

HD static inline uint16_t lookup_witness(const W *table,U shape,U pins) {
    U on=pins&65535,off=pins>>16,free=(shape&~(on|off))>>6;
    W mask=low_mask(on,off);
    U subset=0;
    do {
        U word=(on>>6)|subset;
        W found=table[word]&mask;
        if(found)return uint16_t((word<<6)|smaller_bit(found));
        subset=(subset-free)&free;
    }while(subset);
    return 0;
}

#ifdef __CUDACC__
__global__ void build_witness_index(const unsigned char *table,Config c,SmallLayout box,U shape,W *out) {
    U s=blockIdx.x*blockDim.x+threadIdx.x;
    unsigned hits=__ballot_sync(0xffffffff,s && !(s&~shape) && oscillator(table,c,box,s));
    if(!(s&31))reinterpret_cast<U*>(out)[s>>5]=hits;
}
__global__ void query_witness_index(const W *table,U shape,const U *pins,uint16_t *out,U n) {
    U i=(blockIdx.x*blockDim.x+threadIdx.x)>>5,lane=threadIdx.x&31;
    if(i>=n)return;
    U on=pins[i]&65535,off=pins[i]>>16;
    U free=(shape&~(on|off))>>6,group=0,slices=1;
    for(;free && slices<32;slices<<=1){
        U bit=free&-free;
        if(lane&slices)group|=bit;
        free^=bit;
    }
    U result=65536,subset=0;
    W mask=low_mask(on,off);
    if(lane<slices)do {
        U word=(on>>6)|group|subset;
        W valid=table[word]&mask;
        if(valid){result=word*64+smaller_bit(valid);break;}
        subset=(subset-free)&free;
    }while(subset);
    for(U offset=16;offset;offset>>=1)result=min(result,__shfl_down_sync(0xffffffff,result,offset));
    if(!lane)out[i]=uint16_t(result);
}
#endif

API void index_free(WitnessPlan *p) {
    if(!p)return;
#ifdef __CUDACC__
    for(auto g:p->batch)if(g)cudaGraphExecDestroy(g);
    if(p->stream)cudaStreamDestroy(p->stream);
    cudaFree(p->device);cudaFree(p->pins);cudaFree(p->result);
    if(p->host_pins)cudaFreeHost(p->host_pins);
    if(p->host_result)cudaFreeHost(p->host_result);
#endif
    delete p;
}

API WitnessPlan *index_open(const unsigned char *table,U w,U h,U period,U statorless) {
    if(!table || table[0] || w<1 || w>4 || h<1 || h>4 || period<1 || period>4 ||
       statorless>1 || (period==1 && statorless))return nullptr;
    auto p=new(std::nothrow) WitnessPlan{};
    if(!p)return nullptr;
    for(U y=0;y<h;y++)p->shape|=((1u<<w)-1)<<(4*y);
    Config c={w,h,period,statorless,0,0};
    SmallLayout box={0,p->shape,spread(p->shape)};
#ifdef __CUDACC__
    unsigned char *lut=nullptr;
#define IX_CHECK(expr) if((expr)!=cudaSuccess){cudaFree(lut);index_free(p);return nullptr;}
    IX_CHECK(cudaMalloc(&lut,512))
    IX_CHECK(cudaMemcpy(lut,table,512,cudaMemcpyHostToDevice))
    IX_CHECK(cudaMalloc(&p->device,1024*sizeof(W)))
    build_witness_index<<<256,256>>>(lut,c,box,p->shape,p->device);
    IX_CHECK(cudaGetLastError())
    IX_CHECK(cudaDeviceSynchronize())
    cudaFree(lut);lut=nullptr;
    IX_CHECK(cudaMalloc(&p->pins,128*sizeof(U)))
    IX_CHECK(cudaMalloc(&p->result,128*sizeof(uint16_t)))
    IX_CHECK(cudaMallocHost(&p->host_pins,128*sizeof(U)))
    IX_CHECK(cudaMallocHost(&p->host_result,128*sizeof(uint16_t)))
    IX_CHECK(cudaStreamCreateWithFlags(&p->stream,cudaStreamNonBlocking))
    for(U k=0;k<8;k++){
        U n=1u<<k;cudaGraph_t g=nullptr;
        IX_CHECK(cudaStreamBeginCapture(p->stream,cudaStreamCaptureModeThreadLocal))
        IX_CHECK(cudaMemcpyAsync(p->pins,p->host_pins,n*sizeof(U),cudaMemcpyHostToDevice,p->stream))
        query_witness_index<<<(n+3)/4,128,0,p->stream>>>(p->device,p->shape,p->pins,p->result,n);
        IX_CHECK(cudaMemcpyAsync(p->host_result,p->result,n*sizeof(uint16_t),cudaMemcpyDeviceToHost,p->stream))
        IX_CHECK(cudaStreamEndCapture(p->stream,&g))
        cudaError_t rc=cudaGraphInstantiateWithFlags(&p->batch[k],g,0);
        cudaGraphDestroy(g);IX_CHECK(rc)
    }
#undef IX_CHECK
#else
    U s=0;
    do {
        s=(s-p->shape)&p->shape;
        if(s && oscillator(table,c,box,s)){
            p->bits[s>>6]|=W(1)<<(s&63);
            if(p->ordered.size()<9)p->ordered.push_back(uint16_t(s));
        }
    }while(s);
#endif
    return p;
}

API int index_query(WitnessPlan *p,const U *pins,U n,uint16_t *out) {
    if(!p || !pins || !out || n<1 || n>128)return -1;
    for(U i=0;i<n;i++){
        U on=pins[i]&65535,off=pins[i]>>16;
        if((on&off) || ((on|off)&~p->shape))return -4;
    }
#ifdef __CUDACC__
    U k=0;while((1u<<k)<n)++k;
    std::memcpy(p->host_pins,pins,n*sizeof(U));
    std::memset(p->host_pins+n,0,((1u<<k)-n)*sizeof(U));
    if(cudaGraphLaunch(p->batch[k],p->stream)!=cudaSuccess || cudaStreamSynchronize(p->stream)!=cudaSuccess)return -1;
    std::memcpy(out,p->host_result,n*sizeof(uint16_t));
#else
    if(p->ordered.size()<=8){
        for(U i=0;i<n;i++){
            U on=pins[i]&65535,off=pins[i]>>16;
            out[i]=0;
            for(U v:p->ordered)if((v&on)==on && !(v&off)){out[i]=uint16_t(v);break;}
        }
    }else{
        for(U i=0;i<n;i++)out[i]=lookup_witness(p->bits.data(),p->shape,pins[i]);
    }
#endif
    return 0;
}
