"""In-process counters for the geometrically pruned CUDA seed searches."""
from contextlib import contextmanager
import ctypes as C
from pathlib import Path
from time import perf_counter

from life_search import Query, MOD


def kernel_mode(q):
    if q in (Query(count=1 << 20, period=4, dx=1, dy=1),
             Query(period=4, dx=1, dy=1, min_pop=5, max_pop=5)):
        return "p4", 5 if q.count == MOD else 0
    if q == Query(count=q.count, transient=q.transient, period=2, primitive=True,
                  min_pop=3, max_pop=3):
        return "precursor", q.transient
    raise ValueError("CUDA seed supports the two P4 southeast domains and contiguous three-cell P2 precursors")


@contextmanager
def seed_session(path, query):
    """Reuse the CUDA context, buffers, and (for dense P4) prepared graph."""
    mode, param = kernel_mode(query)
    lib = C.CDLL(str(Path(path).resolve()))
    out = (C.c_uint64 * 2)()
    state = C.c_void_p()
    graph = C.c_void_p()
    native_time = C.c_double()
    open_device = lib.p4_gpu_open if mode == "p4" else lib.precursor_gpu_open
    open_device.argtypes = [C.POINTER(C.c_void_p)]
    lib.p4_gpu_close.argtypes = [C.c_void_p]
    start = perf_counter()
    status = open_device(C.byref(state))
    if status:
        raise RuntimeError(f"CUDA seed initialization failed ({status})")
    try:
        if mode == "p4" and param == 0:
            setup = lib.p4_gpu_graph_prepare
            setup.argtypes = [C.c_void_p, C.c_uint, C.c_uint, C.c_int, C.POINTER(C.c_void_p)]
            lib.p4_gpu_graph_close.argtypes = [C.c_void_p]
            lib.p4_gpu_graph_close.restype = None
            status = setup(state, query.count, param, 1, C.byref(graph))
            if status:
                raise RuntimeError(f"CUDA P4 graph preparation failed ({status})")
            kernel = lib.p4_gpu_graph_run
            kernel.argtypes = [C.c_void_p, C.POINTER(C.c_uint64), C.POINTER(C.c_double)]
            args = (graph, out, C.byref(native_time))
        elif mode == "p4":
            kernel = lib.p4_gpu_quotient
            kernel.argtypes = [C.c_void_p, C.c_uint, C.c_uint, C.POINTER(C.c_uint64), C.POINTER(C.c_double)]
            args = (state, query.count, param, out, C.byref(native_time))
        else:
            kernel = lib.precursor_gpu_count
            kernel.argtypes = [C.c_void_p, C.c_uint, C.c_uint, C.POINTER(C.c_uint64)]
            args = (state, query.count, param, out)
        initialized = perf_counter() - start

        def count():
            if not state:
                raise RuntimeError("CUDA seed session is closed")
            before = perf_counter()
            error = kernel(*args)
            elapsed = perf_counter() - before
            if error:
                raise RuntimeError(f"CUDA seed search failed ({error})")
            return dict(engine="cuda-reflection" if mode == "p4" else "cuda-d4",
                        processed=query.count, hits=out[0], sum_ids=out[1], exhaustive=True,
                        initialization_seconds=initialized, batch_seconds=elapsed)

        yield count
    finally:
        if graph:
            lib.p4_gpu_graph_close(graph)
        lib.p4_gpu_close(state)
        state.value = None


def count_seed(q, path):
    """Run one complete search using the same engine as a warmed session."""
    with seed_session(path, q) as count:
        return count()
