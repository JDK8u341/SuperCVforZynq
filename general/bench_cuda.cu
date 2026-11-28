/* CUDA comparison for general/native.py's compact whole-plane query plan.
   One independent universe per block. No query-specific answers or patterns. */
#include <cuda_runtime.h>
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <vector>
#include "local_math.h"
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif
using Word=unsigned;
struct Site { int word; Word bit; };
struct Check { int at,lo,hi,exact,begin,live_end,end; };
struct Shift { int at,source,dx,dy; };
struct Plan {
    int words,height,horizon,nfree,nfixed,nchecks,nshifts,nsnap,top,bottom,left,right;
    const Site *free,*fixed,*masks;
    const Check *checks;
    const Shift *shifts;
    const int *save;
};
struct Header {
    int w,h,time,nfree,nfixed,checks,shifts;
    int off_free,off_fixed,off_masks,off_checks,off_shifts,off_save,off_ids;
    int procedural,weight,rank,index,lo,hi;
};
__constant__ Word combinations[31][31];
static Word host_choose[31][31]={};
__device__ Word seed_id(int n,int weight,int rank) {
    if (weight<0) return (Word)rank;
    Word seed=0;
    int bit=n-1;
    for(int k=weight;k>0;--k) {
        while(combinations[bit][k]>(Word)rank) --bit;
        rank-=combinations[bit][k];
        seed|=1u<<bit--;
    }
    return seed;
}

__device__ void triple(const Word *row,int x,int w,Word& parity, Word& carry) {
    Word m=row[x], l=(m<<1)|(x ? row[x-1]>>31:0), r=(m>>1)|(x+1<w ? row[x+1]<<31:0);
    parity=l^m^r; carry=(l&r)|(m&(l|r));
}
__device__ Word next_word(const Word *src,int i,int w,int size) {
    if (i<w || i>=size-w) return 0;
    int x=i%w; const Word *row=src+i-x;
    Word a,b,c,d,e,f;
    triple(row-w,x,w,a,d); triple(row,x,w,b,e); triple(row+w,x,w,c,f);
    Word lo=a^b^c, lc=(a&b)|(c&(a|b)), hi=d^e^f, hc=(d&e)|(f&(d|e));
    return (lo & ~hc & (hi^lc)) | (src[i] & ~lo & ((hc&~hi&~lc)|(~hc&hi&lc)));
}
__device__ Word translated(const Word *src,int i,const Header& p,const Shift& s) {
    int y=i/p.w-s.dy, whole=s.dx>=0 ? s.dx/32 : -((-s.dx+31)/32);
    int x=i%p.w-whole, offset=s.dx-whole*32;
    if (y<0 || y>=p.h) return 0;
    const Word *r=src+y*p.w;
    Word v=x>=0 && x<p.w ? r[x]<<offset:0;
    if (offset && x>0 && x<=p.w) v|=r[x-1]>>(32-offset);
    return v;
}
__device__ int population(const Word *src,int size,int *warp_counts) {
    int n=0;
    for (int i=threadIdx.x;i<size;i+=blockDim.x) n+=__popc(src[i]);
    for (int d=16;d;d>>=1) n+=__shfl_down_sync(0xffffffff,n,d);
    if ((threadIdx.x&31)==0) warp_counts[threadIdx.x/32]=n;
    __syncthreads();
    int total=0;
    for (unsigned j=0;j<blockDim.x/32;++j) total+=warp_counts[j];
    __syncthreads();
    return total;
}
__global__ void search(Header p,const Word *data, Word *out,int capacity) {
    __shared__ Word current_id;
    if(threadIdx.x==0) current_id=p.procedural ? seed_id(p.nfree,p.weight,p.rank+blockIdx.x)
                                              : data[p.off_ids+blockIdx.x];
    __syncthreads();
    const int id=current_id,size=p.w*p.h;
    const Site *free=reinterpret_cast<const Site*>(data+p.off_free);
    const Site *fixed=reinterpret_cast<const Site*>(data+p.off_fixed);
    const Site *mask=reinterpret_cast<const Site*>(data+p.off_masks);
    const Check *checks=reinterpret_cast<const Check*>(data+p.off_checks);
    const Shift *shifts=reinterpret_cast<const Shift*>(data+p.off_shifts);
    const int *save=reinterpret_cast<const int*>(data+p.off_save);
    extern __shared__ Word space[];
    __shared__ int warp_counts[8];
    Word *cur=space,*next=cur+size,*snap=next+size;
    for (int i=threadIdx.x;i<size;i+=blockDim.x) cur[i]=0;
    __syncthreads();
    for (int i=threadIdx.x;i<p.nfixed;i+=blockDim.x) atomicOr(cur+fixed[i].word,fixed[i].bit);
    for (int i=threadIdx.x;i<p.nfree;i+=blockDim.x) if ((id>>i)&1)
        atomicOr(cur+free[i].word,free[i].bit);
    __syncthreads();
    int ci=0,si=0;
    for (int t=0;t<=p.time;++t) {
        if (save[t]>=0) {
            for (int i=threadIdx.x;i<size;i+=blockDim.x) snap[save[t]*size+i]=cur[i];
            __syncthreads();
        }
        while (ci<p.checks && checks[ci].at==t) {
            Check c=checks[ci++];
            if(p.procedural && ci-1==p.index) {c.lo=p.lo;c.hi=p.hi;}
            int bad=0;
            for (int j=c.begin+threadIdx.x;j<c.end;j+=blockDim.x)
                bad|=!!(cur[mask[j].word]&mask[j].bit)!=(j<c.live_end);
            if (__syncthreads_or(bad)) return;
            if (c.lo || c.hi<size*32 || c.exact>=0) {
                int n=population(cur,size,warp_counts);
                if (n<c.lo || n>c.hi || (c.exact>=0 && n!=c.exact)) return;
            }
        }
        while (si<p.shifts && shifts[si].at==t) {
            Shift s=shifts[si++];
            const Word *src=snap+s.source*size;
            int bad=0;
            for (int i=threadIdx.x;i<size;i+=blockDim.x) bad|=translated(src,i,p,s)!=cur[i];
            if (__syncthreads_or(bad)) return;
            // A shift can move bits outside the allocated guard.
            if (s.dx || s.dy) {
                int before=population(src,size,warp_counts), after=population(cur,size,warp_counts);
                if (before!=after) return;
            }
        }
        if (t<p.time) {
            for (int i=threadIdx.x;i<size;i+=blockDim.x) next[i]=next_word(cur,i,p.w,size);
            __syncthreads();
            Word *tmp=cur; cur=next; next=tmp;
        }
    }
    if (threadIdx.x==0) {
        unsigned n=atomicAdd(out,1u);
        if (n<(unsigned)capacity) out[1+n]=id;
    }
}

struct Buffer {
    Word *ptr=nullptr;
    size_t words=0;
    cudaError_t grow(size_t required) {
        if (required<=words) return cudaSuccess;
        if (ptr) cudaFree(ptr);
        ptr=nullptr; words=0;
        auto status=cudaMalloc(&ptr,required*sizeof(Word));
        if (status==cudaSuccess) words=required;
        return status;
    }
    ~Buffer() { if (ptr) cudaFree(ptr); }
};
#define GPU(f) do { auto err=(f); if(err!=cudaSuccess) { \
    std::fprintf(stderr,"%s: %s\n",#f,cudaGetErrorString(err)); return -1; }} while (0)

template<class T> static int append(std::vector<Word>& data,const T *v,int count) {
    int at=(int)data.size();
    data.resize(at+sizeof(T)*count/sizeof(Word));
    if(count) std::memcpy(data.data()+at,v,count*sizeof(T));
    return at;
}
static Header geometry(const Plan *p,std::vector<Word>& data) {
    Header h{};
    h.w=p->words; h.h=p->height; h.time=p->horizon;
    h.nfree=p->nfree; h.nfixed=p->nfixed; h.checks=p->nchecks; h.shifts=p->nshifts;
    int nmasks=p->nchecks ? p->checks[p->nchecks-1].end : 0;
    h.off_free=append(data,p->free,p->nfree); h.off_fixed=append(data,p->fixed,p->nfixed);
    h.off_masks=append(data,p->masks,nmasks); h.off_checks=append(data,p->checks,p->nchecks);
    h.off_shifts=append(data,p->shifts,p->nshifts); h.off_save=append(data,p->save,p->horizon+1);
    return h;
}
API int general_scan(const Plan *p,Word first,int weight,int count,Word *ids,int capacity,
                     int stop_after,double budget,int *processed,int *hits,Word *following) {
    // The caller enforces its deadline and witness limit between bounded scans.
    if (stop_after || budget || count<=0) return -1;
    int shared=(2+p->nsnap)*p->words*p->height*(int)sizeof(Word);
    if (shared>48*1024-128) return -1;
    static thread_local Buffer packets,results;
    static thread_local std::vector<Word> data;
    data.clear();
    Header h=geometry(p,data);
    h.off_ids=(int)data.size();
    data.resize(data.size()+count);
    Word id=first;
    for (int i=0;i<count;++i) {
        data[h.off_ids+i]=id;
        if(weight<0 || id==0) ++id;
        else {
            Word low=id & (0u-id), upper=id+low;
            id=upper|(((upper^id)>>2)/low);
        }
    }
    GPU(packets.grow(data.size())); GPU(results.grow(1+capacity));
    GPU(cudaMemcpy(packets.ptr,data.data(),data.size()*sizeof(Word),cudaMemcpyHostToDevice));
    GPU(cudaMemset(results.ptr,0,sizeof(Word)));
    const int threads=std::max(32,std::min(256,32*((p->words*p->height+31)/32)));
    search<<<count,threads,shared>>>(h,packets.ptr,results.ptr,capacity);
    GPU(cudaGetLastError());
    GPU(cudaMemcpy(hits,results.ptr,sizeof(Word),cudaMemcpyDeviceToHost));
    int stored=std::min(*hits,capacity);
    if(stored) {
        GPU(cudaMemcpy(ids,results.ptr+1,sizeof(Word)*stored,cudaMemcpyDeviceToHost));
        std::sort(ids,ids+stored);
    }
    *following=id; *processed=count;
    return 0;
}

struct Prepared {
    Header h{};
    Buffer plan,output;
    int shared=0,threads=0;
};
API void general_gpu_release(Prepared *p) {delete p;}

API int general_gpu_prepare(const Plan *p,Prepared **dst) {
    Prepared *obj=new Prepared();
    *dst=obj;
    // Constant binomial coefficients describe candidate ranks, not outcomes.
    for(int n=0;n<31;++n) {
        host_choose[n][0]=1;
        for(int k=1;k<=n;++k) host_choose[n][k]=host_choose[n-1][k]+host_choose[n-1][k-1];
    }
    GPU(cudaMemcpyToSymbol(combinations,host_choose,sizeof(host_choose)));
    std::vector<Word> data;
    obj->h=geometry(p,data);
    obj->h.procedural=1;
    obj->shared=(2+p->nsnap)*p->words*p->height*sizeof(Word);
    if(obj->shared>48*1024-128) return -1;
    obj->threads=std::min(256,std::max(32,32*((p->words*p->height+31)/32)));
    GPU(obj->plan.grow(data.size()));
    GPU(obj->output.grow(1));
    GPU(cudaMemcpy(obj->plan.ptr,data.data(),data.size()*sizeof(Word),cudaMemcpyHostToDevice));
    return 0;
}

API int general_gpu_count(Prepared *p,Word first,int weight,int count,int index,int lo,int hi) {
    Header h=p->h; h.index=index;h.lo=lo;h.hi=hi;h.weight=weight;h.rank=first;
    if (weight>=0) {
        int k=0; h.rank=0;
        for(int bit=0;bit<h.nfree;++bit)
            if((first>>bit)&1) h.rank+=host_choose[bit][++k];
    }
    GPU(cudaMemset(p->output.ptr,0,sizeof(Word)));
    // Keep long display-attached CUDA workloads below the per-launch watchdog.
    for (int offset=0;offset<count;) {
        int batch=std::min(count-offset,4096);
        search<<<batch,p->threads,p->shared>>>(h,p->plan.ptr,p->output.ptr,0);
        GPU(cudaGetLastError());
        offset+=batch; h.rank+=batch;
    }
    int hits=0;
    GPU(cudaMemcpy(&hits,p->output.ptr,sizeof(Word),cudaMemcpyDeviceToHost));
    return hits;
}

API int general_gpu_prepare_local(const LocalCell *cells,int n,Prepared **dst) {
    Prepared *p=new Prepared();*dst=p;
    size_t bytes=n*sizeof(LocalCell);
    GPU(p->plan.grow(bytes/sizeof(Word)));
    GPU(p->output.grow(n));
    GPU(cudaMemcpy(p->plan.ptr,cells,bytes,cudaMemcpyHostToDevice));
    return 0;
}
__global__ void local_terms(const LocalCell *cells,int n,unsigned long long mask,Word *out) {
    int i=threadIdx.x;
    if(i<n) out[i]=local_count(cells[i],(mask>>i)&1u);
}
API int general_gpu_local(Prepared *p,int n,unsigned long long mask,Word *out) {
    local_terms<<<1,64>>>((const LocalCell*)p->plan.ptr,n,mask,p->output.ptr);
    GPU(cudaGetLastError());
    GPU(cudaMemcpy(out,p->output.ptr,n*sizeof(Word),cudaMemcpyDeviceToHost));
    return 0;
}
struct Batch { Buffer masks,counts; };
API int general_gpu_batch_prepare(int count,unsigned words,Batch **dst) {
    Batch *p=new Batch();*dst=p;
    GPU(p->masks.grow(2u*count));GPU(p->counts.grow((size_t)words*count));return 0;
}
API void general_gpu_batch_release(Batch *p) {delete p;}
struct InlineMasks { unsigned long long value[8]; };
__global__ void local_batch(const LocalCell *cells,int n,unsigned ignored,unsigned words,int count,
                            const unsigned long long *masks,InlineMasks inline_masks,Word *out) {
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i<count) local_product(cells,n,ignored,count<=8?inline_masks.value[i]:masks[i],words,
                              out+(size_t)i*words);
}
API int general_gpu_batch(Prepared *geometry,Batch *p,int n,unsigned ignored,unsigned words,
                          int count,const unsigned long long *masks,Word *out) {
    if(n<64) for(int i=0;i<count;++i) if(masks[i]>>n)return -1;
    InlineMasks in{};
    if(count<=8) std::memcpy(in.value,masks,count*sizeof(*masks));
    else GPU(cudaMemcpy(p->masks.ptr,masks,count*sizeof(*masks),cudaMemcpyHostToDevice));
    local_batch<<<(count+63)/64,64>>>((const LocalCell*)geometry->plan.ptr,n,ignored,words,count,
                                       (const unsigned long long*)p->masks.ptr,in,p->counts.ptr);
    GPU(cudaGetLastError());
    GPU(cudaMemcpy(out,p->counts.ptr,(size_t)words*count*sizeof(Word),cudaMemcpyDeviceToHost));
    return 0;
}
