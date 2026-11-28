/* CPython binding for the same MMIO transaction used by the native worker. */
#define PY_SSIZE_T_CLEAN
#define _POSIX_C_SOURCE 200809L
#include <Python.h>
#include <errno.h>
#include <stdint.h>
#include <time.h>

int p4_run(volatile uint32_t *, uint32_t, uint32_t[5]);
int p4_run_pair(volatile uint32_t *, uint32_t, uint32_t[3]);

static int put(PyObject *d, const char *key, PyObject *value) {
    if (!value) return -1;
    int status=PyDict_SetItemString(d,key,value);
    Py_DECREF(value);
    return status;
}

static PyObject *run(PyObject *module, PyObject *args) {
    (void)module;
    unsigned long addr, cfg, count;
    PyObject *base;
    if(!PyArg_ParseTuple(args,"kkkO!:run",&addr,&cfg,&count,&PyDict_Type,&base)) return NULL;
    struct timespec a,b;
    clock_gettime(CLOCK_MONOTONIC,&a);
    uint32_t w[5];
    int rc=p4_run((volatile uint32_t *)(uintptr_t)addr,(uint32_t)cfg,w);
    if(rc) {errno=-rc; return PyErr_SetFromErrno(PyExc_OSError);}
    clock_gettime(CLOCK_MONOTONIC,&b);
    double wall=b.tv_sec-a.tv_sec+(b.tv_nsec-a.tv_nsec)*1e-9;
    PyObject *d=PyDict_Copy(base);
    if(!d) return NULL;
    if(put(d,"hits",PyLong_FromUnsignedLong(w[0])) ||
       put(d,"sum_ids",PyLong_FromUnsignedLongLong(w[1]+((uint64_t)w[2]<<32))) ||
       put(d,"active_cycles",PyLong_FromUnsignedLong(w[3])) ||
       put(d,"representatives",PyLong_FromUnsignedLong(w[4])) ||
       put(d,"batch_seconds",PyFloat_FromDouble(wall)) ||
       put(d,"candidates_per_second",PyFloat_FromDouble(count/wall))) {
        Py_DECREF(d);return NULL;
    }
    return d;
}

/* A bound callable returns a fresh count/checksum tuple and keeps the shared
 * lock and validity marker alive even if the caller keeps it after close. */
typedef struct {
    volatile uint32_t *regs;
    volatile uint32_t *valid;
    uint32_t cfg;
    PyObject *owner,*acquire,*release;
} Bound;
static void cleanup(PyObject *cap) {
    Bound *b=PyCapsule_GetPointer(cap,"p4.bound");
    if(b) {
        Py_XDECREF(b->owner);Py_XDECREF(b->acquire);Py_XDECREF(b->release);
        PyMem_Free(b);
    }
}
static PyObject *count(PyObject *cap, PyObject *args) {
    (void)args;
    Bound *b=PyCapsule_GetPointer(cap,"p4.bound");
    if(!b) return NULL;
    /* This synchronous call holds the GIL through completion. A path which
     * may release the GIL while using MMIO marks the lease 2 under the lock.
     * Only that case requires acquiring the shared lock here. */
    int contended=(*b->valid==2);
    if(contended) {
        PyObject *tmp=PyObject_CallObject(b->acquire,NULL);
        if(!tmp) return NULL;
        Py_DECREF(tmp);
    }
    uint32_t w[3];
    int rc=*b->valid ? p4_run_pair(b->regs,b->cfg,w) : -EBADF;
    if(contended) {
        PyObject *tmp=PyObject_CallObject(b->release,NULL);
        if(!tmp) return NULL;
        Py_DECREF(tmp);
    }
    if(rc) {errno=-rc;return PyErr_SetFromErrno(PyExc_OSError);}
    return Py_BuildValue("(kK)",(unsigned long)w[0],(unsigned long long)(w[1]+((uint64_t)w[2]<<32)));
}
static PyMethodDef count_method={"count",count,METH_NOARGS,"Execute the search and return (hits, sum_ids)."};
static PyObject *prepare_count(PyObject *module,PyObject *args) {
    (void)module;
    unsigned long addr,cfg,valid;
    PyObject *owner,*lock;
    if(!PyArg_ParseTuple(args,"kkkOO:prepare_count",&addr,&cfg,&valid,&owner,&lock)) return NULL;
    Bound *b=PyMem_Calloc(1,sizeof(*b));
    if(!b) return PyErr_NoMemory();
    b->regs=(volatile uint32_t *)(uintptr_t)addr;
    b->cfg=cfg;b->valid=(volatile uint32_t *)(uintptr_t)valid;
    b->owner=owner;Py_INCREF(owner);
    b->acquire=PyObject_GetAttrString(lock,"acquire");
    b->release=PyObject_GetAttrString(lock,"release");
    if(!b->acquire || !b->release) {
        Py_DECREF(owner);Py_XDECREF(b->acquire);Py_XDECREF(b->release);PyMem_Free(b);return NULL;
    }
    PyObject *cap=PyCapsule_New(b,"p4.bound",cleanup);
    if(!cap) {
        Py_DECREF(owner);Py_DECREF(b->acquire);Py_DECREF(b->release);PyMem_Free(b);return NULL;
    }
    PyObject *fn=PyCFunction_NewEx(&count_method,cap,NULL);
    Py_DECREF(cap);
    return fn;
}
static PyMethodDef methods[]={
    {"run",run,METH_VARARGS,"Execute a configured P4 search."},
    {"prepare_count",prepare_count,METH_VARARGS,"Bind immutable metadata for count-only calls."},
    {NULL,NULL,0,NULL}
};
static struct PyModuleDef module={PyModuleDef_HEAD_INIT,"_p4",NULL,-1,methods,NULL,NULL,NULL,NULL};
PyMODINIT_FUNC PyInit__p4(void) {return PyModule_Create(&module);}
