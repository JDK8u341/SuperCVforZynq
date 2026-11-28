/* GLQ1: a warm request/response process for independent next-generation cells. */
#include "local_math.h"
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <chrono>
#include <vector>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#ifdef SERVICE_CUDA
extern "C" int general_gpu_prepare_local(const LocalCell *,int,void **);
extern "C" int general_gpu_local(void *,int,unsigned long long,unsigned *);
extern "C" void general_gpu_release(void *);
extern "C" int general_gpu_batch_prepare(int,unsigned,void **);
extern "C" void general_gpu_batch_release(void *);
extern "C" int general_gpu_batch(void *,void *,int,unsigned,unsigned,int,const unsigned long long *,unsigned *);
#endif

static bool read_exact(void *buffer,size_t size) {
    return std::fread(buffer,1,size,stdin)==size;
}
static bool write_exact(const void *data,size_t size) {
    return std::fwrite(data,1,size,stdout)==size && std::fflush(stdout)==0;
}
int main(int argc,char **argv) {
    bool profile=argc==2 && !std::strcmp(argv[1],"--profile-native");
    if(argc!=1 && !profile) return 2;
#ifdef _WIN32
    _setmode(_fileno(stdin),_O_BINARY); _setmode(_fileno(stdout),_O_BINARY);
#endif
    char magic[4];
    uint32_t n=0,ignored=0;
    if (!read_exact(magic,4) || std::memcmp(magic,"GLQ1",4) || !read_exact(&n,4) ||
        !read_exact(&ignored,4) || n==0 || n>64 || ignored>32768) return 2;
    std::vector<LocalCell> cells(n);
    unsigned variables=ignored;
    for (auto &cell:cells) {
        unsigned char values[3];
        if (!read_exact(values,3)) return 2;
        cell={values[0],values[1],values[2]};
        if (cell.known+cell.unknown>8 || cell.center>2) return 2;
        variables+=cell.unknown+(cell.center==2);
    }
    const size_t words=variables/32+1;
    std::vector<uint32_t> value(words);
#ifdef SERVICE_CUDA
    void *gpu=nullptr,*batch=nullptr;
    if(general_gpu_prepare_local(cells.data(),n,&gpu)) return 3;
    if(general_gpu_batch_prepare(1,(unsigned)words,&batch)) return 3;
#endif
    if(!write_exact("R",1)) return 3;
    int status=0;
    while (true) {
        uint64_t mask;
        size_t bytes=std::fread(&mask,1,8,stdin);
        if(!bytes && std::feof(stdin)) break;
        if(bytes!=8 || (n<64 && (mask>>n))) {status=2;break;}
        std::chrono::steady_clock::time_point start;
        if(profile) start=std::chrono::steady_clock::now();
#ifdef SERVICE_CUDA
        unsigned long long parameter=mask;
        if(general_gpu_batch(gpu,batch,n,ignored,(unsigned)words,1,&parameter,value.data())) {
            status=3;break;
        }
#else
        local_product(cells.data(),n,ignored,mask,(unsigned)words,value.data());
#endif
        uint64_t ns=profile ? std::chrono::duration_cast<std::chrono::nanoseconds>(
                                  std::chrono::steady_clock::now()-start).count() : 0;
        if(!write_exact(value.data(),words*sizeof(uint32_t))) {status=3;break;}
        if(profile && !write_exact(&ns,sizeof(ns))) {status=3;break;}
    }
#ifdef SERVICE_CUDA
    general_gpu_batch_release(batch);
    general_gpu_release(gpu);
#endif
    return status;
}
