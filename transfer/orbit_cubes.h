// Included after the orbit evaluator. The compiler and both desktop backends
// share the representation consumed by the PL: (required live, free bits).
struct OrbitCube { W live,wild; };
struct CubeCover {
    std::vector<OrbitCube> cubes;
    W nodes=0,projections=0,pairs=0;
    U stored=0;
#ifdef __CUDACC__
    OrbitCube *device=nullptr;
    Pair *result=nullptr;
#endif
};
constexpr U cube_capacity=16384;

struct CubeCompiler {
    const Plan &plan;
    Query query;
    CubeCover &cover;
    W budget;
    const unsigned char *violation,*transition;
    U keys[100]={};
    std::vector<std::pair<U,U>> affected[64];
    enum Verdict { none,all,branch };

    static void rule_tables(const unsigned char *rule,unsigned char *violation,unsigned char *transition){
        U powers[9]; powers[0]=1;
        for(U i=1;i<9;i++)powers[i]=3*powers[i-1];
        // The output and the center often have correlated unknown values.
        // Tabulate their XOR directly. Expand unknowns from lower keys.
        for(U key=0;key<19683;key++){
            U k=key,mask=0,j=0;
            for(;j<9;j++,k/=3){
                U t=k%3;
                if(t==2)break;
                mask|=t<<j;
            }
            if(j==9){
                transition[key]=rule[mask];
                violation[key]=rule[mask]^((mask>>4)&1);
            }
            else {
                U a=violation[key-2*powers[j]],b=violation[key-powers[j]];
                violation[key]=static_cast<unsigned char>(a==b ? a : 2);
                a=transition[key-2*powers[j]];b=transition[key-powers[j]];
                transition[key]=static_cast<unsigned char>(a==b ? a : 2);
            }
        }
    }
    CubeCompiler(const Plan &p,Query q,CubeCover &out,W limit,const unsigned char *err,const unsigned char *trit):
        plan(p),query(q),cover(out),budget(limit),violation(err),transition(trit){
        U powers[9];powers[0]=1;
        for(U i=1;i<9;i++)powers[i]=3*powers[i-1];
        for(U y=0;y<q.h+2;y++)for(U x=0;x<q.w+2;x++){
            U site=y*(q.w+2)+x;
            for(U j=0;j<9;j++){
                int sx=int(x)+int(j%3)-2,sy=int(y)+int(j/3)-2;
                if(sx<0 || sy<0 || sx>=int(q.w) || sy>=int(q.h))continue;
                U bit=8*sy+sx;
                if((q.free>>bit)&1){
                    keys[site]+=2*powers[j];
                    affected[bit].emplace_back(site,powers[j]);
                }else if((q.on>>bit)&1)keys[site]+=powers[j];
            }
        }
    }
    bool possible(W live,W unknown){
        TernaryState phase={live,unknown};
        W common=live;
        // A translated target can extend outside the box. Only initially
        // forced live cells can prove that all completions escape the box.
        W target=live,maybe=unknown;
        if(query.dx==1){
            if(target&0x8080808080808080ull)return false;
            target<<=1;maybe=(maybe&0x7f7f7f7f7f7f7f7full)<<1;
        }else if(query.dx==2){
            if(target&0x0101010101010101ull)return false;
            target>>=1;maybe=(maybe&0xfefefefefefefefeull)>>1;
        }
        if(query.dy==1){if(target>>56)return false;target<<=8;maybe<<=8;}
        if(query.dy==2){if(target&255)return false;target>>=8;maybe>>=8;}
        if(target&~query.shape)return false;
        for(U i=0;i<query.p;i++){
            phase=ternary_step(transition,query,phase);
            if((phase.live&~query.shape) || !((phase.live|phase.unknown)&query.shape))return false;
            if(!i && query.p==2 && query.statorless && (live&phase.live))return false;
            phase.unknown&=query.shape;
            common&=phase.live;
        }
        return !(query.statorless && common) && !((phase.live^target)&query.shape&~(phase.unknown|maybe));
    }
    void split(W mask){
        // Evaluate both necessary projections, then perform exact verification
        // only on their Cartesian product. Count the work before allocating.
        std::vector<W> lists[2];
        for(U s=0;s<2;s++){
            W half=s ? query.free^mask : mask,sub=0;
            do{
                if(++cover.nodes>budget)throw 1;
                ++cover.projections;
                if(possible(query.on|sub,query.free^half))lists[s].push_back(sub);
                sub=(sub-half)&half;
            }while(sub);
        }
        W pairs=W(lists[0].size())*lists[1].size();
        if(pairs>budget-cover.nodes)throw 1;
        cover.nodes+=pairs;cover.pairs=pairs;
        std::vector<W> hits;
        for(W a:lists[0])for(W b:lists[1]){
            W seed=query.on|a|b;
            if(matches(plan.rows.data(),query,seed))hits.push_back(seed);
        }
        std::sort(hits.begin(),hits.end());
        for(W seed:hits){
            OrbitCube c={seed,0};
            // Two adjacent disjoint cubes differing in one fixed literal have
            // a union that is itself a cube. Repeat until no pair can merge.
            while(!cover.cubes.empty()){
                auto prev=cover.cubes.back();
                W delta=c.live^prev.live;
                if(prev.wild!=c.wild || !delta || (delta&(delta-1)))break;
                c.live&=~delta;c.wild|=delta;cover.cubes.pop_back();
            }
            cover.cubes.push_back(c);
        }
        if(cover.cubes.size()>cube_capacity)throw 2;
    }
    Verdict visit(W live,W wild){
        if(++cover.nodes>budget)throw 1;
        bool may_change=false;
        for(U i=0;i<(query.w+2)*(query.h+2);i++){
            U v=violation[keys[i]];
            if(v==1 && query.p==1 && !query.dx && !query.dy)return none;
            may_change|=v!=0;
        }
        if(!may_change)return query.p==1 && !query.dx && !query.dy ? all : none;
        if(!wild)return matches(plan.rows.data(),query,live) ? all : none;
        W bit=wild&-wild;
        U index=0;
        for(W v=bit;v>1;v>>=1)++index;
        auto &sites=affected[index];
        for(auto s:sites)keys[s.first]-=2*s.second;
        auto lo=visit(live,wild^bit);
        for(auto s:sites)keys[s.first]+=s.second;
        auto hi=visit(live|bit,wild^bit);
        for(auto s:sites)keys[s.first]+=s.second;
        if(lo==hi && lo!=branch)return lo;
        if(lo==all)append(live,wild^bit);
        if(hi==all)append(live|bit,wild^bit);
        return branch;
    }
    void append(W live,W wild){
        if(cover.cubes.size()>=cube_capacity)throw 2;
        cover.cubes.push_back({live,wild});
    }
};

// Immutable CPU compiler tables. A worker reuses its last rule across domain
// changes. Set ready only after the entire new table is available.
struct CubeRuleTables {
    Plan plan;
    unsigned char rule[512]={},violation[19683],transition[19683];
    bool ready=false;
    void prepare(const unsigned char *table){
        if(ready && std::equal(table,table+512,rule))return;
        ready=false;
        init_rows(plan,table);
        CubeCompiler::rule_tables(table,violation,transition);
        std::copy(table,table+512,rule);
        ready=true;
    }
};

API void cubes_free(CubeCover *c){
    if(!c)return;
#ifdef __CUDACC__
    cudaFree(c->device);cudaFree(c->result);
#endif
    delete c;
}
// Compilation is bounded explicitly. Failure never returns a partial cover.
API int cubes_compile(const unsigned char *rule,U mode,W on,W off,W budget,W split_mask,CubeCover **out){
    if(!rule || rule[0] || !budget || !out)return -1;
    *out=nullptr;
    Query q={on,0,0,mode&15,(mode>>4)&15,(mode>>8)&7,(mode>>12)&3,(mode>>14)&3,(mode>>11)&1};
    if(!q.w || q.w>8 || !q.h || q.h>8 || !q.p || q.p>6 || q.dx>2 || q.dy>2 ||
       (mode>>16) || (q.statorless && (q.dx || q.dy || q.p==1)))return -1;
    for(U y=0;y<q.h;y++)q.shape|=W((1u<<q.w)-1)<<(8*y);
    if((on&off) || ((on|off)&~q.shape))return -1;
    q.free=q.shape&~(on|off);
    if(split_mask&~q.free)return -1;
    CubeCover *c=new(std::nothrow) CubeCover;
    if(!c)return -4;
    try{
        static thread_local CubeRuleTables tables;
        tables.prepare(rule);
        CubeCompiler compiler(tables.plan,q,*c,budget,tables.violation,tables.transition);
        bool fixed=true;
        for(U i=0;i<(q.w+2)*(q.h+2);i++)fixed&=compiler.violation[compiler.keys[i]]==0;
        if((q.p!=1 || q.dx || q.dy) && split_mask && !fixed)compiler.split(split_mask);
        else if(compiler.visit(on,q.free)==CubeCompiler::all)compiler.append(on,q.free);
#ifdef __CUDACC__
        size_t bytes=c->cubes.size()*sizeof(OrbitCube);
        if((bytes && (cudaMalloc(&c->device,bytes)!=cudaSuccess ||
            cudaMemcpy(c->device,c->cubes.data(),bytes,cudaMemcpyHostToDevice)!=cudaSuccess)) ||
            cudaMalloc(&c->result,sizeof(Pair))!=cudaSuccess)throw 3;
#endif
    }catch(int e){cubes_free(c);return -e-1;}
     catch(...){cubes_free(c);return -4;}
    c->stored=U(c->cubes.size());
    *out=c;return 0;
}
API U cubes_export(CubeCover *c,const OrbitCube **data,W *nodes,W *projections,W *pairs){
    *data=c->cubes.data();*nodes=c->nodes;*projections=c->projections;*pairs=c->pairs;
    return U(c->cubes.size());
}
#ifdef __CUDACC__
__global__ void resident_capture(const unsigned char *rows,Query q,U domain,const Lists *lists,
                                 OrbitCube *seeds,U *total){
    U nb=lists ? lists->lengths[1] : 0;
    U limit=lists ? lists->lengths[0]*nb : domain;
    for(U base=blockIdx.x*blockDim.x;base<limit;base+=gridDim.x*blockDim.x){
        U i=base+threadIdx.x,lane=threadIdx.x&31;
        W seed=0;
        if(i<limit){
            seed=lists ? lists->seeds[0][i/nb]|lists->seeds[1][i%nb] : q.on|deposit(i,q.free);
            if(!matches(rows,q,seed))seed=0;
        }
        U mask=__ballot_sync(~0u,seed!=0);
        if(mask){
            U first=0;
            if(!lane)first=atomicAdd(total,__popc(mask));
            first=__shfl_sync(~0u,first,0);
            U slot=first+__popc(mask&((1u<<lane)-1));
            if(seed && slot<cube_capacity)seeds[slot]={seed,0};
        }
    }
}
#endif
// Build the same singleton-witness table as the programmable logic. Each
// desktop rule plan is reusable and the CUDA witness table stays on-device.
API int cubes_capture(Plan *p,U mode,W on,W off,U domain,W partition,U project,
                      CubeCover **out,U *stats){
    if(!p || !out || !stats || !domain || domain>(1u<<24) || project>1 || mode>>16)return -1;
    *out=nullptr;
    Query q={on,0,0,mode&15,(mode>>4)&15,(mode>>8)&7,(mode>>12)&3,(mode>>14)&3,(mode>>11)&1};
    if(!q.w || q.w>8 || !q.h || q.h>8 || !q.p || q.p>6 || q.dx>2 || q.dy>2 ||
       (q.statorless && (q.p==1 || q.dx || q.dy)))return -1;
    for(U y=0;y<q.h;y++)q.shape|=W((1u<<q.w)-1)<<(8*y);
    q.free=q.shape&~(on|off);
    if((on&off) || ((on|off)&~q.shape) || (partition&~q.free))return -1;
    U bits=0;for(W v=q.free;v;v&=v-1)++bits;
    if(bits>24 || (1u<<bits)!=domain)return -1;
    Projection h[2];
    if(project && (q.dx || q.dy || q.p>2 || !split_projections(q,partition,h)))return -1;
    CubeCover *c=new(std::nothrow) CubeCover;
    if(!c)return -4;
    U found=0,na=0,nb=0;
    try{
#ifdef __CUDACC__
        U capacity=std::min(cube_capacity,domain);
        if(cudaMalloc(&c->device,capacity*sizeof(OrbitCube))!=cudaSuccess ||
           cudaMalloc(&c->result,sizeof(Pair))!=cudaSuccess ||
           cudaMemset(c->result,0,sizeof(U))!=cudaSuccess)throw 4;
        if(project){
            if(!p->lists && cudaMalloc(&p->lists,sizeof(Lists))!=cudaSuccess)throw 4;
            if(cudaMemset(p->lists->lengths,0,2*sizeof(U))!=cudaSuccess)throw 4;
            dim3 grid((std::max(h[0].size,h[1].size)+31)/32,2);
            project_kernel<<<grid,32>>>(p->device,nullptr,q,h[0],h[1],p->lists);
            if(cudaGetLastError()!=cudaSuccess)throw 4;
        }
        resident_capture<<<std::min(256u,(domain+127)/128),128>>>(p->device,q,domain,
            project ? p->lists : nullptr,c->device,reinterpret_cast<U*>(c->result));
        if(cudaGetLastError()!=cudaSuccess ||
           cudaMemcpy(&found,c->result,sizeof(U),cudaMemcpyDeviceToHost)!=cudaSuccess)throw 4;
        if(project){
            U lengths[2];
            if(cudaMemcpy(lengths,p->lists->lengths,sizeof(lengths),cudaMemcpyDeviceToHost)!=cudaSuccess)throw 4;
            na=lengths[0];nb=lengths[1];
        }
#else
        auto capture=[&](W seed){
            if(matches(p->rows.data(),q,seed)){
                if(found<cube_capacity)c->cubes.push_back({seed,0});
                ++found;
            }
        };
        if(project){
            std::vector<W> list[2];
            for(U side=0;side<2;side++){
                W sub=0;
                do{
                    W seed=q.on|sub;
                    if(compatible(p->rows.data(),q,h[side],seed))list[side].push_back(seed);
                    sub=(sub-h[side].cells)&h[side].cells;
                }while(sub);
            }
            na=U(list[0].size());nb=U(list[1].size());
            for(W a:list[0])for(W b:list[1])capture(a|b);
        }else{
            W sub=0;
            do{capture(q.on|sub);sub=(sub-q.free)&q.free;}while(sub);
        }
#endif
    }catch(...){cubes_free(c);return -4;}
    stats[0]=found;stats[1]=na;stats[2]=nb;
    if(found>cube_capacity){cubes_free(c);return 0;}
    c->stored=found;*out=c;return 0;
}
HD static U cube_popcount(W v){
#ifdef __CUDA_ARCH__
    return __popcll(v);
#elif defined(_MSC_VER)
    return unsigned(__popcnt64(v));
#else
    return unsigned(__builtin_popcountll(v));
#endif
}
HD static void intersect_cube(OrbitCube c,W on,W off,Pair &result){
    if((on&~(c.live|c.wild)) || (off&c.live))return;
    W fixed=c.live|on,wild=c.wild&~(on|off);
    if(!(fixed|wild))return;
    U bits=cube_popcount(wild);
    W count=(bits==64 ? 0 : W(1)<<bits)-W(!fixed);
    W minimum=fixed ? fixed : wild&-wild;
    result.count+=count;
    if(minimum<result.minimum)result.minimum=minimum;
}
#ifdef __CUDACC__
__global__ void cubes_kernel(const OrbitCube *c,U n,W on,W off,Pair *result){
    __shared__ Pair warp[8];
    Pair p={0,~W(0)};
    for(U i=threadIdx.x;i<n;i+=blockDim.x)intersect_cube(c[i],on,off,p);
    for(U d=16;d;d/=2){
        p.count+=__shfl_down_sync(~0u,p.count,d);
        W m=__shfl_down_sync(~0u,p.minimum,d);
        if(m<p.minimum)p.minimum=m;
    }
    if(!(threadIdx.x&31))warp[threadIdx.x>>5]=p;
    __syncthreads();
    if(!threadIdx.x){
        for(U i=1;i<blockDim.x/32;i++){
            p.count+=warp[i].count;
            if(warp[i].minimum<p.minimum)p.minimum=warp[i].minimum;
        }
        *result=p;
    }
}
#endif
API int cubes_query(CubeCover *c,W on,W off,Pair *result){
    if(!c || !result || (on&off))return -1;
    U n=c->stored;
#ifdef __CUDACC__
    cubes_kernel<<<1,n<=32 ? 32 : 256>>>(c->device,n,on,off,c->result);
    if(cudaGetLastError()!=cudaSuccess || cudaMemcpy(result,c->result,sizeof(Pair),cudaMemcpyDeviceToHost)!=cudaSuccess)return -2;
#else
    *result={0,~W(0)};
    for(auto cube:c->cubes)intersect_cube(cube,on,off,*result);
#endif
    if(!result->count)result->minimum=0;
    return 0;
}

struct CubePins { W on,off; };
#ifdef __CUDACC__
__global__ void cubes_batch_kernel(const OrbitCube *c,U n,const CubePins *pins,U requests,Pair *out){
    // One warp per query. An entire warp reads the same pins, then consecutive
    // threads read consecutive cubes. There is no atomic result contention.
    U q=(blockIdx.x*blockDim.x+threadIdx.x)>>5;
    if(q>=requests)return;
    CubePins p=pins[q];
    Pair r={0,~W(0)};
    for(U i=threadIdx.x&31;i<n;i+=32)intersect_cube(c[i],p.on,p.off,r);
    for(U d=16;d;d/=2){
        r.count+=__shfl_down_sync(~0u,r.count,d);
        W m=__shfl_down_sync(~0u,r.minimum,d);if(m<r.minimum)r.minimum=m;
    }
    if(!(threadIdx.x&31)){if(!r.count)r.minimum=0;out[q]=r;}
}
__global__ void cubes_large_batch(const OrbitCube *c,U n,const CubePins *pins,Pair *out){
    __shared__ Pair warp[8];
    CubePins query=pins[blockIdx.x];
    Pair p={0,~W(0)};
    for(U i=threadIdx.x;i<n;i+=blockDim.x)intersect_cube(c[i],query.on,query.off,p);
    for(U d=16;d;d/=2){
        p.count+=__shfl_down_sync(~0u,p.count,d);
        W m=__shfl_down_sync(~0u,p.minimum,d);if(m<p.minimum)p.minimum=m;
    }
    if(!(threadIdx.x&31))warp[threadIdx.x>>5]=p;
    __syncthreads();
    if(threadIdx.x==0){
        for(U i=1;i<blockDim.x/32;i++){
            p.count+=warp[i].count;if(warp[i].minimum<p.minimum)p.minimum=warp[i].minimum;
        }
        if(!p.count)p.minimum=0;
        out[blockIdx.x]=p;
    }
}
#endif
struct CubeBatch {
    const CubeCover *cover;
    U capacity;
#ifdef __CUDACC__
    CubePins *inputs=nullptr;
    Pair *outputs=nullptr;
#endif
};
API void cubes_batch_free(CubeBatch *b){
    if(!b)return;
#ifdef __CUDACC__
    cudaFree(b->outputs);cudaFree(b->inputs);
#endif
    delete b;
}
API CubeBatch *cubes_batch_open(CubeCover *c,U n){
    if(!c || !n)return nullptr;
    CubeBatch *b=new(std::nothrow) CubeBatch{c,n};
    if(!b)return nullptr;
#ifdef __CUDACC__
    if(cudaMalloc(&b->inputs,size_t(n)*sizeof(CubePins))!=cudaSuccess ||
       cudaMalloc(&b->outputs,size_t(n)*sizeof(Pair))!=cudaSuccess){cubes_batch_free(b);return nullptr;}
#endif
    return b;
}
API int cubes_batch(CubeBatch *b,const CubePins *pins,Pair *out,U n,W box){
    if(!b || !pins || !out || n>b->capacity || !n)return -1;
    for(U j=0;j<n;j++)if((pins[j].on&pins[j].off) || ((pins[j].on|pins[j].off)&~box))return -1;
#ifdef __CUDACC__
    if(cudaMemcpy(b->inputs,pins,sizeof(CubePins)*n,cudaMemcpyHostToDevice)!=cudaSuccess)return -2;
    U cubes=b->cover->stored;
    if(cubes>=512)cubes_large_batch<<<n,256>>>(b->cover->device,cubes,b->inputs,b->outputs);
    else cubes_batch_kernel<<<(n+3)/4,128>>>(b->cover->device,cubes,b->inputs,n,b->outputs);
    if(cudaGetLastError()!=cudaSuccess ||
       cudaMemcpy(out,b->outputs,sizeof(Pair)*n,cudaMemcpyDeviceToHost)!=cudaSuccess)return -2;
#else
    for(U j=0;j<n;j++){
        Pair p={0,~W(0)};
        for(auto c:b->cover->cubes)intersect_cube(c,pins[j].on,pins[j].off,p);
        if(!p.count)p.minimum=0;
        out[j]=p;
    }
#endif
    return 0;
}
