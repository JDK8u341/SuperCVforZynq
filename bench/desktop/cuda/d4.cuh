// Geometric 8-cell ring representatives for full D4. No Life outcomes in ROM.
__constant__ unsigned d4_seeds[43], d4_views[43];

__host__ __device__ static bool ring_cell(int x, int y) {
    int i=x-2, j=y-2;
    return i*i+j*j==5;
}

__host__ __device__ static unsigned image5(unsigned seed, unsigned g) {
    unsigned image=0;
    #pragma unroll
    for (int p=0; p<25; ++p) {
        int x=(g&1) ? 4-p%5 : p%5;
        int y=(g&2) ? 4-p/5 : p/5;
        image |= ((seed>>p)&1) << ((g&4) ? 5*x+y : 5*y+x);
    }
    return image;
}

static cudaError_t load_d4_geometry() {
    unsigned seeds[43]={},views[43]={},k=0;
    for(unsigned value=0;value<256;++value) {
        unsigned seed=0, images[8], selected=0, bit=0;
        for(int i=0;i<25;++i) if(ring_cell(i%5,i/5))
            seed |= ((value>>bit++)&1) << i;
        for(unsigned g=0;g<8;++g) {
            images[g]=image5(seed,g);
            bool first=true;
            for(unsigned j=0;j<g;++j) if(images[j]==images[g]) first=false;
            if(first) selected |= 1u<<g;
        }
        if(*std::min_element(images,images+8)==seed) {
            if(k==43) std::abort();
            seeds[k]=seed; views[k++]=selected;
        }
    }
    if(k!=43) std::abort();
    cudaError_t rc=cudaMemcpyToSymbol(d4_seeds,seeds,sizeof seeds);
    if(rc!=cudaSuccess) return rc;
    return cudaMemcpyToSymbol(d4_views,views,sizeof views);
}

__global__ void blinker_d4(unsigned first,unsigned end,U64 *out,unsigned limit=1u<<25,
                           unsigned horizon=256) {
    unsigned index=first+((blockIdx.x*blockDim.x+threadIdx.x)>>4);
    if(index>=end) return;
    unsigned kind=index>>17, residual=index&131071, seed=d4_seeds[kind];
    int bit=0,y=threadIdx.x&15;
    #pragma unroll
    for(int p=0;p<25;++p) if(!ring_cell(p%5,p/5)) seed|=((residual>>bit++)&1)<<p;
    unsigned group=0xffffu<<(threadIdx.x&16);
    unsigned row=seed_row(seed,y),prev=0,history=0;
    // The union of all eight allowed windows is 0..14 on each axis.
    // A straight triple on a physical border produces an exterior birth.
    // Explicitly check all four borders before clipping the next state.
    for(unsigned generation=1; generation<=horizon+2; ++generation) {
        unsigned left=(__ballot_sync(group,row&1)>>(threadIdx.x&16))&32767;
        unsigned right=(__ballot_sync(group,row&16384)>>(threadIdx.x&16))&32767;
        if((left&(left>>1)&(left>>2)) || (right&(right>>1)&(right>>2)) ||
           __any_sync(group, (y==0 || y==14) && (row&(row>>1)&(row>>2)))) return;
        unsigned next=next_row(row,group)&32767;
        if(y==15) next=0;
        history |= unsigned(__any_sync(group,next&1))
                | (unsigned(__any_sync(group,next&16384))<<1)
                | (unsigned(__any_sync(group,y==0 && next))<<2)
                | (unsigned(__any_sync(group,y==14 && next))<<3);
        if((history&3)==3 || (history&12)==12 || __all_sync(group,next==row)) return;
        if(generation>=2 && __all_sync(group,next==prev)) {
            unsigned pop=__popc(((generation^horizon)&1)?row:next);
            for(int step=8;step;step>>=1) pop+=__shfl_xor_sync(group,pop,step,16);
            if(!y && pop==3) {
                unsigned n=0,total=0;
                for(unsigned g=0;g<8;++g) if((d4_views[kind]>>g)&1) {
                    if((history&(1u<<(g&1))) || (history&(4u<<((g>>1)&1)))) continue;
                    unsigned id=image5(seed,g);
                    if(id<limit) {++n; total+=id;}
                }
                if(n) {atomicAdd(out,static_cast<U64>(n)); atomicAdd(out+1,static_cast<U64>(total));}
            }
            return;
        }
        prev=row; row=next;
    }
}
