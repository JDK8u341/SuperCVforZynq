"""CUDA bindings for native scans and reusable general-search geometry."""
import ctypes as C
import importlib.util
from pathlib import Path
import weakref

from general.native import Plan, Unsupported
from general.prepared import LocalCell


class CUDAScanner:
    def __init__(self, path):
        self.dll = C.CDLL(str(Path(path).resolve()))
        self.scan = self.dll.general_scan
        self.scan.argtypes = [C.POINTER(Plan), C.c_uint32, C.c_int, C.c_int, C.POINTER(C.c_uint32),
                              C.c_int, C.c_int, C.c_double, C.POINTER(C.c_int), C.POINTER(C.c_int),
                              C.POINTER(C.c_uint32)]
        self.scan.restype = C.c_int

    def validate(self, plan):
        # The CUDA kernel uses 32 bytes of static shared memory for warp
        # counts plus a shared seed ID. Allow room for static alignment.
        if (2 + plan.nsnap) * plan.words * plan.height * 4 > 48 * 1024 - 128:
            raise Unsupported("CUDA board and snapshots exceed 48 KiB of block shared memory")

    def __call__(self, *args):
        return self.scan(*args)

class GPUHandle:
    def __init__(self,dll,pointer,release=None):
        self.pointer=pointer
        self.finalizer=weakref.finalize(self,release or dll.general_gpu_release,pointer)


class GPUBackend:
    def __init__(self,path):
        self.dll=C.CDLL(str(path.resolve()))
        self.module=None
        ext=path.resolve().with_name("_local_cuda.pyd")
        if ext.exists():
            spec=importlib.util.spec_from_file_location("_local_cuda",str(ext))
            self.module=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.module)
        ptr=C.c_void_p; out=C.POINTER(ptr)
        self.dll.general_gpu_prepare.argtypes=[C.POINTER(Plan),out]
        self.dll.general_gpu_count.argtypes=[ptr,C.c_uint32]+[C.c_int]*5
        self.dll.general_gpu_prepare_local.argtypes=[C.POINTER(LocalCell),C.c_int,out]
        self.dll.general_gpu_local.argtypes=[ptr,C.c_int,C.c_uint64,C.POINTER(C.c_uint32)]
        self.dll.general_gpu_release.argtypes=[ptr]
        self.dll.general_gpu_release.restype=None
        self.dll.general_gpu_batch_prepare.argtypes=[C.c_int,C.c_uint,out]
        self.dll.general_gpu_batch_release.argtypes=[ptr]
        self.dll.general_gpu_batch_release.restype=None
        self.dll.general_gpu_batch.argtypes=[ptr,ptr,C.c_int,C.c_uint,C.c_uint,C.c_int,
                                            C.POINTER(C.c_uint64),C.POINTER(C.c_uint32)]

    def make(self,fn,*args):
        ptr=C.c_void_p()
        status=fn(*args,C.byref(ptr))
        handle=GPUHandle(self.dll,ptr)
        if status: raise RuntimeError("CUDA layout allocation or upload failed")
        return handle

    def prepare_grid(self,plan):
        return self.make(self.dll.general_gpu_prepare,C.byref(plan))

    def grid(self,handle,first,weight,n,index,lo,hi):
        return self.dll.general_gpu_count(handle.pointer,first,weight,n,index,lo,hi)

    def prepare_local(self,cells):
        return self.make(self.dll.general_gpu_prepare_local,cells,len(cells))

    def notebook_callable(self,layout,ignored):
        return self.module.make(layout,ignored) if self.module and ignored<=32768 else None

    def local(self,handle,n,bits,out):
        if self.dll.general_gpu_local(handle.pointer,n,bits,out):
            raise RuntimeError("CUDA local terms failed")

    def setup_batch(self,handle,n,ignored,words,size,inputs,outputs):
        ptr=C.c_void_p()
        status=self.dll.general_gpu_batch_prepare(size,words,C.byref(ptr))
        batch=GPUHandle(self.dll,ptr,self.dll.general_gpu_batch_release)
        if status: raise RuntimeError("CUDA batch allocation failed")
        fn=self.dll.general_gpu_batch
        return lambda:fn(handle.pointer,batch.pointer,n,ignored,words,size,inputs,outputs)



