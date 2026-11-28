/* Direct Python integer result for one prepared dynamic next-cell template. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include "local_math.h"
#include <cstdint>
#include <new>
#include <vector>
#ifdef SERVICE_CUDA
extern "C" int general_gpu_prepare_local(const LocalCell*,int,void**);
extern "C" int general_gpu_batch_prepare(int,unsigned,void**);
extern "C" void general_gpu_batch_release(void*);
extern "C" void general_gpu_release(void*);
extern "C" int general_gpu_batch(void*,void*,int,unsigned,unsigned,int,const unsigned long long*,unsigned*);
#endif
namespace {
struct Geometry {
    std::vector<LocalCell> cells;
    std::vector<unsigned> result;
    unsigned ignored=0;
#ifdef SERVICE_CUDA
    void *gpu=nullptr,*batch=nullptr;
    ~Geometry() { if(batch) general_gpu_batch_release(batch); if(gpu) general_gpu_release(gpu); }
#endif
};
constexpr const char *capsule_name="life.general.local.v1";
void destroy(PyObject *capsule) {delete static_cast<Geometry*>(PyCapsule_GetPointer(capsule,capsule_name));}
PyObject *count(PyObject *capsule,PyObject *parameter) {
    if(!PyLong_CheckExact(parameter)) {PyErr_SetString(PyExc_ValueError,"expected an integer template");return nullptr;}
    unsigned long long mask=PyLong_AsUnsignedLongLong(parameter);
    if(PyErr_Occurred()) return nullptr;
    auto *g=static_cast<Geometry*>(PyCapsule_GetPointer(capsule,capsule_name));
    if(!g)return nullptr;
    int n=(int)g->cells.size();
    if(n<64 && mask>>n) {PyErr_SetString(PyExc_ValueError,"template bits exceed prepared sites");return nullptr;}
    unsigned words=(unsigned)g->result.size();
#ifdef SERVICE_CUDA
    if(general_gpu_batch(g->gpu,g->batch,n,g->ignored,words,1,&mask,g->result.data())) {
        PyErr_SetString(PyExc_RuntimeError,"CUDA launch or result transfer failed");return nullptr;
    }
#else
    local_product(g->cells.data(),n,g->ignored,mask,words,g->result.data());
#endif
    // Supported board and desktop are little-endian full-API CPython.
#if PY_VERSION_HEX >= 0x030E0000
    return PyLong_FromUnsignedNativeBytes(g->result.data(),words*sizeof(unsigned),Py_ASNATIVEBYTES_LITTLE_ENDIAN);
#else
    return _PyLong_FromByteArray(reinterpret_cast<const unsigned char*>(g->result.data()),
                                 words*sizeof(unsigned),1,0);
#endif
}
PyMethodDef eval_method={"count",count,METH_O,"Return an exact count for the current template bits."};
PyObject *make(PyObject *,PyObject *args) {
    const char *bytes;Py_ssize_t size;unsigned ignored;
    if(!PyArg_ParseTuple(args,"y#I",&bytes,&size,&ignored)) return nullptr;
    if(size<=0||size%3||size>3*64||ignored>32768) {
        PyErr_SetString(PyExc_ValueError,"invalid local geometry size");return nullptr;
    }
    const unsigned char *v=(const unsigned char*)bytes;
    Geometry *g=new(std::nothrow) Geometry;
    if(!g) return PyErr_NoMemory();
    g->ignored=ignored;
    unsigned unknown=ignored;
    try {
        for(Py_ssize_t i=0;i<size;i+=3) {
            if(v[i]+v[i+1]>8 || v[i+2]>2) {
                delete g;PyErr_SetString(PyExc_ValueError,"invalid neighborhood geometry");return nullptr;
            }
            g->cells.push_back({v[i],v[i+1],v[i+2]});
            unknown+=v[i+1]+(v[i+2]==2);
        }
        g->result.resize(unknown/32+1);
    } catch(const std::bad_alloc&) {delete g;return PyErr_NoMemory();}
#ifdef SERVICE_CUDA
    if(general_gpu_prepare_local(g->cells.data(),(int)g->cells.size(),&g->gpu) ||
       general_gpu_batch_prepare(1,(unsigned)g->result.size(),&g->batch)) {
        delete g;PyErr_SetString(PyExc_RuntimeError,"CUDA geometry allocation/upload failed");return nullptr;
    }
#endif
    PyObject *cap=PyCapsule_New(g,capsule_name,destroy);
    if(!cap){delete g;return nullptr;}
    PyObject *call=PyCFunction_NewEx(&eval_method,cap,nullptr);
    Py_DECREF(cap);
    return call;
}
PyMethodDef methods[]={{"make",make,METH_VARARGS,"Bind neighborhood geometry, without solving a template."},
                       {nullptr,nullptr,0,nullptr}};
#ifdef SERVICE_CUDA
PyModuleDef module={PyModuleDef_HEAD_INIT,"_local_cuda",nullptr,-1,methods};
#else
PyModuleDef module={PyModuleDef_HEAD_INIT,"_local_native",nullptr,-1,methods};
#endif
}
#ifdef SERVICE_CUDA
PyMODINIT_FUNC PyInit__local_cuda() {return PyModule_Create(&module);}
#else
PyMODINIT_FUNC PyInit__local_native() {return PyModule_Create(&module);}
#endif
