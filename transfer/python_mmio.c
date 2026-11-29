/* Optional CPython fast path for returning native counts through the public Python API. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <string.h>
#include "mmio.h"

static PyObject *submit_error(int code) {
    PyErr_Format(PyExc_OSError,"PL search submission failed with code %d",code);
    return NULL;
}

static PyObject *run_row(PyObject *self,PyObject *obj) {
    Py_buffer buf;
    if(PyObject_GetBuffer(obj,&buf,PyBUF_WRITABLE)<0) return NULL;
    struct plan *p=buf.buf;
    if(buf.len!=sizeof(*p) || p->programs<1 || p->programs>2) {
        PyBuffer_Release(&buf);
        PyErr_SetString(PyExc_ValueError,"invalid row-transfer plan");
        return NULL;
    }
    int status;
    Py_BEGIN_ALLOW_THREADS
    status=transfer_submit(p);
    Py_END_ALLOW_THREADS
    uint64_t result=p->result;
    uint32_t cycles=p->cycles;
    PyBuffer_Release(&buf);
    return status ? submit_error(status) : Py_BuildValue("KI",(unsigned long long)result,cycles);
}

struct batch {
    volatile uint32_t *reg;
    uint32_t n;
    const uint32_t *queries;
    uint32_t *answers,*cycles;
};
static PyObject *run_batch(PyObject *self,PyObject *obj) {
    Py_buffer buf;
    if(PyObject_GetBuffer(obj,&buf,PyBUF_SIMPLE)<0) return NULL;
    struct batch *p=buf.buf;
    if(buf.len!=sizeof(*p) || !p->n) {
        PyBuffer_Release(&buf);
        PyErr_SetString(PyExc_ValueError,"invalid signature plan");
        return NULL;
    }
    int status;
    Py_BEGIN_ALLOW_THREADS
    status=signature_batch(p->reg,p->queries,p->n,p->answers,p->cycles);
    Py_END_ALLOW_THREADS
    PyObject *out=NULL,*clocks=NULL,*pair=NULL;
    if(status) submit_error(status);
    else if((out=PyList_New(p->n)) && (clocks=PyList_New(p->n))) {
        for(uint32_t i=0;i<p->n;++i) {
            PyObject *answer=PyLong_FromUnsignedLong(p->answers[i]);
            PyObject *cycle=PyLong_FromUnsignedLong(p->cycles[i]);
            if(!answer || !cycle) {
                Py_XDECREF(answer);Py_XDECREF(cycle);
                goto close;
            }
            PyList_SET_ITEM(out,i,answer);PyList_SET_ITEM(clocks,i,cycle);
        }
        pair=PyTuple_Pack(2,out,clocks);
    }
close:
    Py_XDECREF(out);Py_XDECREF(clocks);PyBuffer_Release(&buf);
    return pair;
}

struct seam_submit {
    volatile uint32_t *reg;
    const struct seam_index *index;
    uint32_t cold,remove_empty;
};

static PyObject *run_seam(PyObject *self,PyObject *args) {
    PyObject *plan,*masks;
    if(!PyArg_ParseTuple(args,"OO",&plan,&masks))return NULL;
    Py_buffer pb,mb;
    if(PyObject_GetBuffer(plan,&pb,PyBUF_SIMPLE)<0)return NULL;
    if(PyObject_GetBuffer(masks,&mb,PyBUF_C_CONTIGUOUS|PyBUF_FORMAT)<0) {
        PyBuffer_Release(&pb);return NULL;
    }
    PyObject *a=NULL,*c=NULL,*pair=NULL;
    if(pb.len!=sizeof(struct seam_submit) || mb.ndim!=2 || !mb.shape || mb.shape[1]!=2 ||
       mb.shape[0]<1 || mb.shape[0]>UINT32_MAX || mb.itemsize!=4 ||
       !(strcmp(mb.format,"I")==0 || strcmp(mb.format,"L")==0)) {
        PyErr_SetString(PyExc_ValueError,"expected contiguous native uint32 [on,off] rows");
        goto close;
    }
    unsigned n=(unsigned)mb.shape[0];
    a=PyByteArray_FromStringAndSize(NULL,mb.len);
    c=PyByteArray_FromStringAndSize(NULL,mb.len/2);
    if(!a || !c)goto close;
    struct seam_submit *p=pb.buf;
    uint64_t *out=(uint64_t*)PyByteArray_AS_STRING(a);
    uint32_t *ticks=(uint32_t*)PyByteArray_AS_STRING(c);
    uint32_t *words=mb.buf;
    int status;
    Py_BEGIN_ALLOW_THREADS
    status=seam_run(p->reg,p->index,words,n,p->cold,out,ticks);
    if(!status && p->remove_empty)
        for(unsigned i=0;i<n;++i)out[i]-=(words[2*i]==0);
    Py_END_ALLOW_THREADS
    if(status==-4)PyErr_SetString(PyExc_ValueError,"invalid midpoint masks");
    else if(status)submit_error(status);
    else pair=PyTuple_Pack(2,a,c);
close:
    Py_XDECREF(a);Py_XDECREF(c);PyBuffer_Release(&mb);PyBuffer_Release(&pb);
    return pair;
}

struct marginal_batch {
    volatile uint32_t *reg;
    uint32_t address,row_mask;
};
static PyObject *run_marginal(PyObject *self,PyObject *args) {
    PyObject *plan,*masks,*buffer,*flush;
    if(!PyArg_ParseTuple(args,"OOOO",&plan,&masks,&buffer,&flush))return NULL;
    Py_buffer pb={0},mb={0},dma={0};
    PyObject *out=NULL,*value=NULL;
    if(PyObject_GetBuffer(plan,&pb,PyBUF_SIMPLE)<0 ||
       PyObject_GetBuffer(masks,&mb,PyBUF_C_CONTIGUOUS|PyBUF_FORMAT)<0 ||
       PyObject_GetBuffer(buffer,&dma,PyBUF_WRITABLE)<0) goto close;
    if(pb.len!=sizeof(struct marginal_batch) || mb.ndim!=2 || !mb.shape ||
       mb.shape[1]!=2 || mb.shape[0]<1 || mb.shape[0]>128 || mb.itemsize!=4 ||
       (strcmp(mb.format,"I") && strcmp(mb.format,"L")) || dma.len<mb.len) {
        PyErr_SetString(PyExc_ValueError,"expected 1..128 contiguous native uint32 mask pairs");
        goto close;
    }
    out=PyByteArray_FromStringAndSize(NULL,mb.len);
    if(!out)goto close;
    struct marginal_batch *p=pb.buf;
    unsigned control=p->row_mask;
    if(mb.shape[0]!=1)control&=255;
    if(!(control&512)) {
        memcpy(dma.buf,mb.buf,mb.len);
        PyObject *synced=PyObject_CallObject(flush,NULL);
        if(!synced)goto close;
        Py_DECREF(synced);
    }
    uint32_t ticks;
    int status;
    Py_BEGIN_ALLOW_THREADS
    status=marginal_submit(p->reg,p->address,mb.buf,(uint32_t)mb.shape[0],control,
                           (uint64_t*)PyByteArray_AS_STRING(out),&ticks);
    Py_END_ALLOW_THREADS
    if(status==-4)PyErr_SetString(PyExc_ValueError,"invalid midpoint masks");
    else if(status)submit_error(status);
    else value=Py_BuildValue("OI",out,ticks);
close:
    Py_XDECREF(out);
    if(dma.obj)PyBuffer_Release(&dma);
    if(mb.obj)PyBuffer_Release(&mb);
    if(pb.obj)PyBuffer_Release(&pb);
    return value;
}
struct frontier_desc {
    volatile uint32_t *reg;
    uint32_t mode,w,h,period,statorless;
    uint64_t on,off;
};
static PyObject *frontier_next(PyObject *self,PyObject *args) {
    PyObject *plan,*lut;
    unsigned resume,budget;
    if(!PyArg_ParseTuple(args,"OOII",&plan,&lut,&resume,&budget))return NULL;
    Py_buffer desc={0},table={0};
    PyObject *ret=NULL;
    if(PyObject_GetBuffer(plan,&desc,PyBUF_SIMPLE)<0 || PyObject_GetBuffer(lut,&table,PyBUF_SIMPLE)<0)goto close;
    if(desc.len!=sizeof(struct frontier_desc) || table.len!=512 || !budget || budget>1000000) {
        PyErr_SetString(PyExc_ValueError,"invalid temporal search descriptor");goto close;
    }
    struct frontier_desc *d=desc.buf;
    uint64_t seed=0;uint32_t ticks=0;
    int rc;
    Py_BEGIN_ALLOW_THREADS
    rc=frontier_step(d->reg,d->mode|(resume?65536:0),budget,d->on,d->off,&seed,&ticks);
    if(rc==1 && frontier_verify(table.buf,d->w,d->h,d->period,d->statorless,d->on,d->off,seed))rc=-4;
    Py_END_ALLOW_THREADS
    if(rc<0)submit_error(rc);
    else ret=Py_BuildValue("iKI",rc,(unsigned long long)seed,ticks);
close:
    if(table.obj)PyBuffer_Release(&table);
    if(desc.obj)PyBuffer_Release(&desc);
    return ret;
}
static PyObject *frontier_first(PyObject *self,PyObject *args) {
    PyObject *plan,*lut;
    if(!PyArg_ParseTuple(args,"OO",&plan,&lut))return NULL;
    Py_buffer desc={0},table={0};
    PyObject *ret=NULL;
    if(PyObject_GetBuffer(plan,&desc,PyBUF_SIMPLE)<0 || PyObject_GetBuffer(lut,&table,PyBUF_SIMPLE)<0)goto close;
    if(desc.len!=sizeof(struct frontier_desc) || table.len!=512){
        PyErr_SetString(PyExc_ValueError,"invalid temporal search descriptor");goto close;
    }
    struct frontier_desc *d=desc.buf;
    uint64_t seed=0,total=0;
    uint32_t mode=d->mode,ticks=0;
    int rc;
    do {
        Py_BEGIN_ALLOW_THREADS
        rc=frontier_step(d->reg,mode,1000000,d->on,d->off,&seed,&ticks);
        if(rc==1 && frontier_verify(table.buf,d->w,d->h,d->period,d->statorless,d->on,d->off,seed))rc=-4;
        Py_END_ALLOW_THREADS
        if(rc<0){submit_error(rc);goto close;}
        total+=ticks;
        mode|=65536;
        if(rc==2 && PyErr_CheckSignals()<0)goto close;
    } while(rc==2);
    if(rc==1)ret=Py_BuildValue("KK",(unsigned long long)seed,(unsigned long long)total);
    else if(rc==0)ret=Py_BuildValue("OK",Py_None,(unsigned long long)total);
    else PyErr_SetString(PyExc_RuntimeError,"invalid frontier outcome");
close:
    if(table.obj)PyBuffer_Release(&table);
    if(desc.obj)PyBuffer_Release(&desc);
    return ret;
}
static PyObject *run_witness_index(PyObject *self,PyObject *args) {
    unsigned long long address;
    unsigned mode;
    PyObject *masks;
    if(!PyArg_ParseTuple(args,"KIO",&address,&mode,&masks))return NULL;
    Py_buffer buf={0};
    if(PyObject_GetBuffer(masks,&buf,PyBUF_C_CONTIGUOUS|PyBUF_FORMAT)<0)return NULL;
    PyObject *result=NULL;
    if(buf.ndim!=1 || !buf.shape || buf.shape[0]<1 || buf.shape[0]>128 || buf.itemsize!=4 ||
       (strcmp(buf.format,"I") && strcmp(buf.format,"L"))){
        PyErr_SetString(PyExc_ValueError,"expected 1..128 native uint32 masks");
    } else {
        unsigned n=(unsigned)buf.shape[0];
        result=PyByteArray_FromStringAndSize(NULL,2*n);
        if(result){
            int rc;uint32_t ticks;
            uint16_t *out=(uint16_t*)PyByteArray_AS_STRING(result);
            Py_BEGIN_ALLOW_THREADS
            rc=witness_index_submit((volatile uint32_t*)(uintptr_t)address,mode,buf.buf,n,out,&ticks);
            Py_END_ALLOW_THREADS
            if(rc){
                Py_CLEAR(result);
                if(rc==-4)PyErr_SetString(PyExc_ValueError,"overlapping or out-of-bounds pins");
                else submit_error(rc);
            }
        }
    }
    PyBuffer_Release(&buf);
    return result;
}
static PyObject *run_index_buffers(PyObject *self,PyObject *arg) {
    Py_buffer view;
    if(PyObject_GetBuffer(arg,&view,PyBUF_WRITABLE)<0)return NULL;
    struct index_buffers *plan=view.buf;
    if(view.len!=sizeof(*plan) || !plan->count || plan->count>128){
        PyBuffer_Release(&view);
        PyErr_SetString(PyExc_ValueError,"invalid witness batch descriptor");
        return NULL;
    }
    int rc;
    Py_BEGIN_ALLOW_THREADS
    rc=witness_batch_submit(plan,NULL);
    Py_END_ALLOW_THREADS
    PyBuffer_Release(&view);
    if(rc==-4){PyErr_SetString(PyExc_ValueError,"overlapping or out-of-bounds pins");return NULL;}
    if(rc)return submit_error(rc);
    Py_RETURN_NONE;
}
// Borrow the current input array for the duration of the synchronous search.
// A plan with count zero returns a new array payload; prepared plans reuse seeds.
static PyObject *run_index_array(PyObject *self,PyObject *args) {
    PyObject *descriptor,*raw,*out=NULL;
    Py_buffer pb={0},mb={0};
    if(!PyArg_ParseTuple(args,"OO",&descriptor,&raw))return NULL;
    if(PyObject_GetBuffer(descriptor,&pb,PyBUF_SIMPLE)<0 ||
       PyObject_GetBuffer(raw,&mb,PyBUF_C_CONTIGUOUS|PyBUF_FORMAT)<0)goto close;
    if(pb.len!=sizeof(struct index_buffers) || mb.ndim!=1 || !mb.shape ||
       mb.shape[0]<1 || mb.shape[0]>128 || mb.itemsize!=4 ||
       (strcmp(mb.format,"I") && strcmp(mb.format,"L"))) {
        PyErr_SetString(PyExc_ValueError,"expected 1..128 contiguous native uint32 masks");goto close;
    }
    struct index_buffers plan=*(struct index_buffers*)pb.buf;
    if(plan.count && plan.count!=mb.shape[0]) {
        PyErr_SetString(PyExc_ValueError,"wrong prepared batch length");goto close;
    }
    plan.count=(unsigned)mb.shape[0];plan.pins=mb.buf;
    if(!plan.seeds) {
        out=PyByteArray_FromStringAndSize(NULL,2*plan.count);
        if(!out)goto close;
        plan.seeds=(uint16_t*)PyByteArray_AS_STRING(out);
    } else {Py_INCREF(Py_None);out=Py_None;}
    int rc;
    Py_BEGIN_ALLOW_THREADS
    rc=witness_batch_submit(&plan,NULL);
    Py_END_ALLOW_THREADS
    if(rc) {
        Py_CLEAR(out);
        if(rc==-4)PyErr_SetString(PyExc_ValueError,"overlapping or out-of-bounds pins");
        else submit_error(rc);
    }
close:
    if(mb.obj)PyBuffer_Release(&mb);
    if(pb.obj)PyBuffer_Release(&pb);
    return out;
}
struct orbit_descriptor {
    volatile uint32_t *reg;
    uint32_t mode;
    uint64_t on,off;
};
static PyObject *orbit_range(PyObject *self,PyObject *args) {
    PyObject *descriptor;
    unsigned size,resume;
    if(!PyArg_ParseTuple(args,"OII",&descriptor,&size,&resume))return NULL;
    Py_buffer view;
    if(PyObject_GetBuffer(descriptor,&view,PyBUF_SIMPLE)<0)return NULL;
    if(view.len!=sizeof(struct orbit_descriptor) || !size || size>(1u<<24) || resume>1){
        PyBuffer_Release(&view);
        PyErr_SetString(PyExc_ValueError,"invalid orbit scan descriptor");
        return NULL;
    }
    struct orbit_descriptor *p=view.buf;
    uint64_t minimum=0,count=0;uint32_t cycles=0;
    int status;
    Py_BEGIN_ALLOW_THREADS
    status=orbit_pipe_range(p->reg,p->mode|(resume<<16),size,p->on,p->off,&minimum,&count,&cycles);
    Py_END_ALLOW_THREADS
    PyBuffer_Release(&view);
    if(status<0)return submit_error(status);
    return Py_BuildValue("iKKI",status,(unsigned long long)minimum,(unsigned long long)count,cycles);
}
struct split_descriptor {
    volatile uint32_t *reg;
    uint32_t mode;
    uint64_t on,off,partition;
};
struct split_answer {
    uint64_t minimum;
    uint32_t count,cycles,lists;
};
static int split_submit(const struct split_descriptor *p,int resident,struct split_answer *out) {
    volatile uint32_t *reg=p->reg;
    if(reg[1]&1)return -1;
    if(!resident) {
        reg[2]=p->mode;
        reg[4]=(uint32_t)p->partition;reg[5]=(uint32_t)(p->partition>>32);
        reg[9]=(uint32_t)p->on;reg[10]=(uint32_t)(p->on>>32);
        reg[11]=(uint32_t)p->off;reg[12]=(uint32_t)(p->off>>32);
    }
    __sync_synchronize();
    reg[1]=1;
    uint32_t flags;
    for(unsigned i=0;!((flags=reg[1])&2);++i)
        if(i==10000000)return -2;
    if(flags&4)return -3;
    out->count=reg[15];out->cycles=reg[8];out->lists=reg[33];
    out->minimum=out->count ? reg[6]|((uint64_t)reg[7]<<32) : 0;
    return 0;
}
static PyObject *orbit_split_search(PyObject *self,PyObject *args) {
    PyObject *arg;
    int resident;
    if(!PyArg_ParseTuple(args,"Op",&arg,&resident))return NULL;
    Py_buffer view;
    if(PyObject_GetBuffer(arg,&view,PyBUF_SIMPLE)<0)return NULL;
    if(view.len!=sizeof(struct split_descriptor)){
        PyBuffer_Release(&view);
        PyErr_SetString(PyExc_ValueError,"invalid orbit split descriptor");
        return NULL;
    }
    const struct split_descriptor *p=view.buf;
    struct split_answer out;
    int status;
    Py_BEGIN_ALLOW_THREADS
    status=split_submit(p,resident,&out);
    Py_END_ALLOW_THREADS
    PyBuffer_Release(&view);
    if(status)return submit_error(status);
    return Py_BuildValue("KKIII",(unsigned long long)out.count,(unsigned long long)out.minimum,
                         out.lists&2047,out.lists>>16,out.cycles);
}
// A prepared Python callable keeps the descriptor and its fallback alive.
// Share exactly the same mutex as the cold path and session teardown.
static PyObject *split_prepared(PyObject *self,PyObject *args) {
    PyObject *resident,*desc,*base,*keys,*acquire,*release,*fallback;
    if(!PyArg_ParseTuple(args,"O!OO!O!OOO",&PyList_Type,&resident,&desc,&PyDict_Type,&base,
                         &PyTuple_Type,&keys,&acquire,&release,&fallback))return NULL;
    if(PyList_GET_SIZE(resident)!=1 || PyTuple_GET_SIZE(keys)!=5){PyErr_SetString(PyExc_ValueError,"invalid split session");return NULL;}
    PyObject *locked=PyObject_CallObject(acquire,NULL);
    if(!locked)return NULL;
    Py_DECREF(locked);
    int hit=PyList_GET_ITEM(resident,0)==desc;
    struct split_answer out;
    int rc=0;
    if(hit){
        Py_buffer view;
        if(PyObject_GetBuffer(desc,&view,PyBUF_SIMPLE)<0)rc=-4;
        else {
            if(view.len!=sizeof(struct split_descriptor))rc=-4;
            else {
                Py_BEGIN_ALLOW_THREADS
                rc=split_submit(view.buf,1,&out);
                Py_END_ALLOW_THREADS
            }
            PyBuffer_Release(&view);
        }
        if(rc){Py_INCREF(Py_None);PyList_SetItem(resident,0,Py_None);}
    }
    PyObject *unlocked=PyObject_CallObject(release,NULL);
    if(!unlocked)return NULL;
    Py_DECREF(unlocked);
    if(!hit)return PyObject_CallObject(fallback,NULL);
    if(rc)return submit_error(rc);
    unsigned a=out.lists&2047,b=out.lists>>16;
    // Reuse immutable key objects owned by the private prototype. The public
    // result is always an independent dictionary with a fresh census.
    PyObject *values[]={PyLong_FromUnsignedLong(out.count),
        out.count ? PyLong_FromUnsignedLongLong(out.minimum) : NULL,
        PyLong_FromUnsignedLong(a*b),Py_BuildValue("(II)",a,b),PyLong_FromUnsignedLong(out.cycles)};
    if(!out.count){Py_INCREF(Py_None);values[1]=Py_None;}
    PyObject *result=PyDict_Copy(base);
    for(unsigned i=0;i<5;++i){
        if(result && (!values[i] || PyDict_SetItem(result,PyTuple_GET_ITEM(keys,i),values[i])<0))Py_CLEAR(result);
        Py_XDECREF(values[i]);
    }
    return result;
}
static PyObject *orbit_ternary_pack(PyObject *self,PyObject *arg) {
    Py_buffer input;
    if(PyObject_GetBuffer(arg,&input,PyBUF_SIMPLE)<0)return NULL;
    if(input.len!=512){
        PyBuffer_Release(&input);
        PyErr_SetString(PyExc_ValueError,"expected 512 binary neighborhood outputs");
        return NULL;
    }
    uint8_t *a=PyMem_Malloc(19683),*b=PyMem_Malloc(19683);
    if(!a || !b){
        PyMem_Free(a);PyMem_Free(b);PyBuffer_Release(&input);return PyErr_NoMemory();
    }
    memcpy(a,input.buf,512);
    PyBuffer_Release(&input);
    PyObject *packed=PyBytes_FromStringAndSize(NULL,1231*sizeof(uint32_t));
    if(packed){
        uint32_t words[1231]={0};
        unsigned size=512;
        for(unsigned stride=1;stride<=6561;stride*=3){
            for(unsigned src=0,dst=0;src<size;src+=2*stride,dst+=3*stride){
                memcpy(b+dst,a+src,2*stride);
                for(unsigned k=0;k<stride;++k){
                    unsigned x=a[src+k],y=a[src+stride+k];
                    b[dst+2*stride+k]=(uint8_t)(x==y ? x : 2);
                }
            }
            size=size/2*3;
            uint8_t *swap=a;a=b;b=swap;
        }
        for(unsigned i=0;i<size;++i)words[i/16]|=(uint32_t)a[i]<<(2*(i%16));
        memcpy(PyBytes_AS_STRING(packed),words,sizeof(words));
    }
    PyMem_Free(a);PyMem_Free(b);
    return packed;
}
static PyObject *orbit_ternary_load(PyObject *self,PyObject *args) {
    unsigned long long address;
    Py_buffer words,binary;
    if(!PyArg_ParseTuple(args,"Ky*y*",&address,&words,&binary))return NULL;
    if(words.len!=1231*sizeof(uint32_t) || binary.len!=16*sizeof(uint32_t)) {
        PyBuffer_Release(&words);PyBuffer_Release(&binary);
        PyErr_SetString(PyExc_ValueError,"invalid ternary or binary rule table");
        return NULL;
    }
    volatile uint32_t *reg=(volatile uint32_t*)(uintptr_t)address;
    const uint32_t *table=words.buf;
    Py_BEGIN_ALLOW_THREADS
    for(unsigned i=0;i<1231;++i){
        if(!(i&511))reg[34]=i>>9;
        reg[512+(i&511)]=table[i];
    }
    const uint32_t *exact=binary.buf;
    for(unsigned i=0;i<16;++i)reg[16+i]=exact[i];
    __sync_synchronize();
    Py_END_ALLOW_THREADS
    PyBuffer_Release(&words);PyBuffer_Release(&binary);
    Py_RETURN_NONE;
}
// The on-chip compiler stores up to 16384 exact seeds. A full census is
// always returned; its table becomes queryable only when every seed fits.
static PyObject *cube_compile_pl(PyObject *self,PyObject *args){
    unsigned long address;
    unsigned mode,domain,projected;
    unsigned long long on,off,partition;
    Py_buffer rules;
    if(!PyArg_ParseTuple(args,"kIIIKKKy*",&address,&mode,&domain,&projected,&on,&off,&partition,&rules))return NULL;
    volatile uint32_t *r=(volatile uint32_t *)address;
    if((rules.len!=64 && rules.len!=0) || !domain || domain>(1u<<24) || projected>1 || (r[1]&1) || !(r[14]&2)){
        PyBuffer_Release(&rules);PyErr_SetString(PyExc_ValueError,"invalid PL orbit compilation");return NULL;
    }
    if(rules.len){
        uint32_t words[16];memcpy(words,rules.buf,sizeof(words));
        for(unsigned i=0;i<16;i++)r[16+i]=words[i];
    }
    PyBuffer_Release(&rules);
    r[9]=on;r[10]=on>>32;r[11]=off;r[12]=off>>32;
    r[48]=partition;r[49]=partition>>32;r[2]=mode;r[3]=domain;
    r[5]=0x40000000u|(projected<<29);
    __sync_synchronize();
    r[1]=1;
    uint32_t flags=0;
    int timeout=0;
    Py_BEGIN_ALLOW_THREADS
    for(unsigned i=0;!((flags=r[1])&2);++i)if(i==10000000){timeout=1;break;}
    Py_END_ALLOW_THREADS
    if(timeout)return submit_error(-2);
    unsigned outcome=r[13],cycles=r[8],lists=r[33];
    unsigned long long count=r[15]|((unsigned long long)r[32]<<32);
    r[5]=0;r[2]=0;r[3]=(!(flags&4) && !outcome && count<=16384) ? (unsigned)count : 0;
    __sync_synchronize();
    if((flags&4) || outcome)return submit_error(-3);
    return Py_BuildValue("KIII",count,cycles,lists&2047,lists>>16);
}
static PyObject *cube_load(PyObject *self,PyObject *args){
    unsigned long address;
    Py_buffer buf;
    if(!PyArg_ParseTuple(args,"ky*",&address,&buf))return NULL;
    volatile uint32_t *regs=(volatile uint32_t *)address;
    if(buf.len%16 || buf.len>16384*16 || (regs[1]&1)){
        PyBuffer_Release(&buf);
        PyErr_SetString(PyExc_ValueError,"invalid cube upload or busy device");
        return NULL;
    }
    for(Py_ssize_t i=0;i<buf.len/16;i++){
        uint32_t words[4];
        memcpy(words,(const char *)buf.buf+16*i,16);
        for(unsigned j=0;j<4;j++)regs[16+j]=words[j];
        regs[20]=(uint32_t)i;
    }
    __sync_synchronize();
    regs[2]=0;regs[3]=(uint32_t)(buf.len/16);
    PyBuffer_Release(&buf);
    Py_RETURN_NONE;
}
static int cube_read(volatile uint32_t *r,uint64_t on,uint64_t off,
                     uint64_t *count,uint64_t *minimum,uint32_t *cycles){
    if(r[1]&1)return -1;
    r[9]=(uint32_t)on;r[10]=on>>32;r[11]=(uint32_t)off;r[12]=off>>32;
    __sync_synchronize();
    r[1]=1;
    uint32_t status;
    for(unsigned i=0;!((status=r[1])&2);++i)if(i==1000000)return -2;
    if(status&4)return -3;
    *count=r[15]|((uint64_t)r[32]<<32);
    *minimum=*count ? r[6]|((uint64_t)r[7]<<32) : 0;
    *cycles=r[8];return 0;
}
static PyObject *cube_result(unsigned long address,uint64_t on,uint64_t off,PyObject *live,
                             PyObject *base,PyObject *keys,PyObject *acquire,PyObject *release){
    if(PyList_GET_SIZE(live)!=1 || PyTuple_GET_SIZE(keys)<3){
        PyErr_SetString(PyExc_ValueError,"invalid cube session");return NULL;
    }
    PyObject *locked=PyObject_CallObject(acquire,NULL);
    if(!locked)return NULL;
    Py_DECREF(locked);
    uint64_t count=0,minimum=0;uint32_t cycles=0;
    int closed=PyList_GET_ITEM(live,0)!=Py_True;
    int status=closed ? 0 : cube_read((volatile uint32_t *)address,on,off,&count,&minimum,&cycles);
    PyObject *unlocked=PyObject_CallObject(release,NULL);
    if(!unlocked)return NULL;
    Py_DECREF(unlocked);
    if(closed){PyErr_SetString(PyExc_RuntimeError,"cube session is closed");return NULL;}
    if(status)return submit_error(status);
    PyObject *values[]={PyLong_FromUnsignedLongLong(count),minimum ? PyLong_FromUnsignedLongLong(minimum) : NULL,
                        PyLong_FromUnsignedLong(cycles)};
    if(!minimum){Py_INCREF(Py_None);values[1]=Py_None;}
    PyObject *result=PyDict_Copy(base);
    for(unsigned i=0;i<3;i++){
        if(result && (!values[i] || PyDict_SetItem(result,PyTuple_GET_ITEM(keys,i),values[i])<0))Py_CLEAR(result);
        Py_XDECREF(values[i]);
    }
    return result;
}
static PyObject *cube_prepared(PyObject *self,PyObject *args){
    unsigned long address;
    unsigned long long on,off;
    PyObject *live,*base,*keys,*acquire,*release;
    if(!PyArg_ParseTuple(args,"kKKO!O!O!OO",&address,&on,&off,&PyList_Type,&live,
                         &PyDict_Type,&base,&PyTuple_Type,&keys,&acquire,&release))return NULL;
    return cube_result(address,on,off,live,base,keys,acquire,release);
}
static int cube_coordinates(PyObject *cells,uint64_t box,uint64_t *mask){
    *mask=0;
    if(!cells)return 0;
    if(!PyList_Check(cells) && !PyTuple_Check(cells))return -1;
    for(Py_ssize_t i=0;i<PySequence_Fast_GET_SIZE(cells);i++){
        PyObject *p=PySequence_Fast_GET_ITEM(cells,i);
        if((!PyList_Check(p) && !PyTuple_Check(p)) || PySequence_Fast_GET_SIZE(p)!=2)return -1;
        PyObject *px=PySequence_Fast_GET_ITEM(p,0),*py=PySequence_Fast_GET_ITEM(p,1);
        if(!PyLong_CheckExact(px) || !PyLong_CheckExact(py))return -1;
        long x=PyLong_AsLong(px),y=PyLong_AsLong(py);
        if(x<0 || x>7 || y<0 || y>7){PyErr_Clear();return -1;}
        uint64_t bit=UINT64_C(1)<<(8*y+x);
        if(!(box&bit))return -1;
        *mask|=bit;
    }
    return 0;
}
// Fresh coordinate queries avoid a temporary prepared callable. Reuse only
// immutable keys; the returned dictionary and its candidate count are new.
static PyObject *cube_coordinates_query(PyObject *self,PyObject *args){
    unsigned long address;
    unsigned long long box,fixed_on,fixed_off;
    PyObject *live,*base,*keys,*acquire,*release,*pins;
    if(!PyArg_ParseTuple(args,"kKKKO!O!O!OOO!",&address,&box,&fixed_on,&fixed_off,&PyList_Type,&live,
            &PyDict_Type,&base,&PyTuple_Type,&keys,&acquire,&release,&PyDict_Type,&pins))return NULL;
    if(PyTuple_GET_SIZE(keys)!=6){PyErr_SetString(PyExc_ValueError,"invalid cube session");return NULL;}
    PyObject *a=PyDict_GetItemWithError(pins,PyTuple_GET_ITEM(keys,3));
    PyObject *b=PyDict_GetItemWithError(pins,PyTuple_GET_ITEM(keys,4));
    if(PyErr_Occurred())return NULL;
    uint64_t on,off;
    if(PyDict_Size(pins)!=(a!=NULL)+(b!=NULL) || cube_coordinates(a,box,&on) ||
       cube_coordinates(b,box,&off) || (on&off)){
        PyErr_SetString(PyExc_ValueError,"invalid or overlapping initial coordinates");return NULL;
    }
    PyObject *n;
    if((fixed_on&off) || (fixed_off&on))n=PyLong_FromLong(0);
    else{
        unsigned bits=__builtin_popcountll(box&~(fixed_on|fixed_off|on|off));
        if(bits<64)n=PyLong_FromUnsignedLongLong(UINT64_C(1)<<bits);
        else{
            PyObject *one=PyLong_FromLong(1),*shift=PyLong_FromLong(64);
            n=(one && shift) ? PyNumber_Lshift(one,shift) : NULL;
            Py_XDECREF(one);Py_XDECREF(shift);
        }
    }
    if(!n)return NULL;
    PyObject *result=cube_result(address,on,off,live,base,keys,acquire,release);
    if(result && PyDict_SetItem(result,PyTuple_GET_ITEM(keys,5),n)<0)Py_CLEAR(result);
    Py_DECREF(n);
    return result;
}
static PyObject *cube_batch(PyObject *self,PyObject *args){
    unsigned long address;
    unsigned long long box;
    Py_buffer in,out;
    if(!PyArg_ParseTuple(args,"kKy*w*",&address,&box,&in,&out))return NULL;
    int error=0;
    if(in.len!=out.len || !in.len || in.len%16)error=-1;
    for(Py_ssize_t i=0;!error && i<in.len;i+=16){
        uint64_t p[2];memcpy(p,(const char *)in.buf+i,sizeof(p));
        if((p[0]&p[1]) || ((p[0]|p[1])&~box))error=-1;
    }
    volatile uint32_t *r=(volatile uint32_t *)address;
    if(!error && (r[1]&1))error=-3;
    if(!error){
        Py_BEGIN_ALLOW_THREADS
        for(Py_ssize_t i=0;i<in.len;i+=16){
            uint32_t p[4];memcpy(p,(const char *)in.buf+i,sizeof(p));
            for(unsigned j=0;j<4;j++)r[9+j]=p[j];
            __sync_synchronize();r[1]=1;
            uint32_t status;
            for(unsigned k=0;!((status=r[1])&2);k++)if(k==1000000){error=-2;break;}
            if(error || (status&4)){if(!error)error=-3;break;}
            uint32_t a[4];a[0]=r[15];a[1]=r[32];a[2]=r[6];a[3]=r[7];
            memcpy((char *)out.buf+i,a,sizeof(a));
        }
        Py_END_ALLOW_THREADS
    }
    PyBuffer_Release(&in);PyBuffer_Release(&out);
    if(error==-1){PyErr_SetString(PyExc_ValueError,"invalid pins or cube batch size");return NULL;}
    if(error)return submit_error(error);
    Py_RETURN_NONE;
}
static PyObject *cube_dma_batch(PyObject *self,PyObject *args){
    unsigned long address;
    unsigned physical,n;
    unsigned long long box;
    Py_buffer in,out,page;
    int coherent;
    PyObject *flush,*invalidate;
    if(!PyArg_ParseTuple(args,"kIIKy*w*w*pOO",&address,&physical,&n,&box,&in,&out,&page,
                         &coherent,&flush,&invalidate))return NULL;
    int status=0;
    if(!n || n>128 || in.len!=16*n || out.len!=in.len || page.len!=4096 || (physical&4095))status=-1;
    for(unsigned j=0;!status && j<n;j++){
        uint64_t p[2];memcpy(p,(char *)in.buf+16*j,16);
        if((p[0]&p[1]) || ((p[0]|p[1])&~box))status=-1;
    }
    volatile uint32_t *r=(volatile uint32_t *)address;
    if(!status && (r[1]&1))status=-3;
    if(!status){
        memcpy(page.buf,in.buf,in.len);
        if(!coherent){
            PyObject *ok=PyObject_CallObject(flush,NULL);
            if(!ok)status=-4;else Py_DECREF(ok);
        }
    }
    if(!status){
        __sync_synchronize();
        r[4]=physical;r[5]=0x80000000|n;r[1]=1;
        uint32_t flags;
        for(unsigned i=0;!((flags=r[1])&2);i++)if(i==1000000){status=-2;break;}
        if(flags&4)status=-3;
        r[5]=0;
        __sync_synchronize();
        if(!status && !coherent){
            PyObject *ok=PyObject_CallObject(invalidate,NULL);
            if(!ok)status=-4;else Py_DECREF(ok);
        }
        if(!status)memcpy(out.buf,(char *)page.buf+2048,out.len);
    }
    PyBuffer_Release(&in);PyBuffer_Release(&out);PyBuffer_Release(&page);
    if(status==-1){PyErr_SetString(PyExc_ValueError,"invalid DMA cube batch or pins");return NULL;}
    if(status==-4)return NULL;
    if(status)return submit_error(status);
    Py_RETURN_NONE;
}
static PyMethodDef methods[]={
    {"cube_coordinates_query",cube_coordinates_query,METH_VARARGS,"Validate initial coordinates and query the PL in one call."},
    {"cube_compile_pl",cube_compile_pl,METH_VARARGS,"Build a complete bounded orbit index directly in PL memory."},
    {"cube_dma_batch",cube_dma_batch,METH_VARARGS,"Submit one page of orbit constraints through HP0."},
    {"cube_batch",cube_batch,METH_VARARGS,"Count a buffer of independent templates on the PL."},
    {"cube_load",cube_load,METH_VARARGS,"Install a disjoint cover in the PL banks."},
    {"cube_prepared",cube_prepared,METH_VARARGS,"Intersect the resident cover with new pins and return the census."},
    {"split_prepared",split_prepared,METH_VARARGS,"Execute the current template and return the public census result."},
    {"orbit_ternary_pack",orbit_ternary_pack,METH_O,"Expand a binary rule into a packed ternary transition table."},
    {"orbit_ternary_load",orbit_ternary_load,METH_VARARGS,"Upload a packed three-valued transition table."},
    {"orbit_split_search",orbit_split_search,METH_VARARGS,"Project two subdomains and verify their product on the PL."},
    {"orbit_range",orbit_range,METH_VARARGS,"Count exact orbits in one resumable segment."},
    {"run_index_array_v2",run_index_array,METH_VARARGS,"Search fresh input directly and return all witnesses."},
    {"run_index_buffers_v2",run_index_buffers,METH_O,"Submit a fresh MMIO or DMA batch from existing host buffers."},
    {"run_witness_index",run_witness_index,METH_VARARGS,"Return the minimum seed of each independent template."},
    {"frontier_first",frontier_first,METH_VARARGS,"Search to the first verified witness or exhaustion."},
    {"frontier_next",frontier_next,METH_VARARGS,"Search one PL time slice and replay a returned oscillator."},
    {"run_marginal",run_marginal,METH_VARARGS,"Submit changing masks to the resident BRAM histogram."},
    {"run_seam",run_seam,METH_VARARGS,"Evaluate live midpoint masks on resident PL frontiers."},
    {"run_row",run_row,METH_O,"Submit one prepared row-transfer query."},
    {"run_batch",run_batch,METH_O,"Submit prepared rule descriptors and return counts and cycles."},
    {NULL,NULL,0,NULL}
};
static struct PyModuleDef module={PyModuleDef_HEAD_INIT,"_mmio",NULL,-1,methods};
PyMODINIT_FUNC PyInit__mmio(void) {return PyModule_Create(&module);}
