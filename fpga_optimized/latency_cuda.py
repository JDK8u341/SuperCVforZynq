"""Measure a Python-to-CUDA synchronous query in a warm native Windows process."""
import ctypes as ct
import json
from pathlib import Path
import platform
import sys
import time
from fpga_optimized.latency import measure


def main():
    start=time.perf_counter_ns()
    lib=ct.CDLL(str(Path(sys.argv[1]).resolve()))
    addr=ct.c_void_p()
    lib.p4_gpu_open.argtypes=[ct.POINTER(ct.c_void_p)]
    routine=lib.p4_gpu_quotient if "--symmetry" in sys.argv[3:] else lib.p4_gpu_run
    graph_mode="--graph" in sys.argv[3:]
    routine.argtypes=[ct.c_void_p,ct.c_uint,ct.c_uint,ct.POINTER(ct.c_uint64),ct.POINTER(ct.c_double)]
    lib.p4_gpu_graph_prepare.argtypes=[ct.c_void_p,ct.c_uint,ct.c_uint,ct.c_int,ct.POINTER(ct.c_void_p)]
    lib.p4_gpu_graph_run.argtypes=[ct.c_void_p,ct.POINTER(ct.c_uint64),ct.POINTER(ct.c_double)]
    lib.p4_gpu_graph_close.argtypes=[ct.c_void_p]
    lib.p4_gpu_graph_close.restype=None
    lib.p4_gpu_close.argtypes=[ct.c_void_p]
    rc=lib.p4_gpu_open(ct.byref(addr))
    if rc:
        raise RuntimeError(f"cuda open {rc}")
    report={"python":platform.python_version(),"open_seconds":(time.perf_counter_ns()-start)*1e-9,
            "kernel":routine.__name__,"graph":graph_mode,"queries":{}}
    try:
        for name,count,pop,hits,checksum in (("recurrence",1<<20,0,24,4415796),
                                              ("five_cell_gliders",1<<25,5,36,141439284)):
            output=(ct.c_uint64*2)()
            timing=ct.c_double()
            graph=ct.c_void_p()
            setup=time.perf_counter_ns()
            if graph_mode:
                rc=lib.p4_gpu_graph_prepare(addr,count,pop,int("--symmetry" in sys.argv[3:]),ct.byref(graph))
                if rc:
                    raise RuntimeError(f"cuda graph prepare {rc}")
                def execute():
                    return lib.p4_gpu_graph_run(graph,output,ct.byref(timing))
            else:
                def execute():
                    return routine(addr,count,pop,output,ct.byref(timing))
            setup_seconds=(time.perf_counter_ns()-setup)*1e-9
            # Only the CUDA context, buffers and input metadata are reused.
            # Every call regenerates seeds, evolves, matches and reads the GPU.
            def eager():
                err=execute()
                if err:
                    raise RuntimeError(f"cuda search {err}")
                return dict(engine="cuda",processed=count,hits=output[0],sum_ids=output[1],
                            batch_seconds=timing.value)
            report["queries"][name]=measure(eager,hits,checksum)
            report["queries"][name]["prepare_seconds"]=setup_seconds
            def count_pair():
                err=execute()
                if err:
                    raise RuntimeError(f"cuda search {err}")
                return output[0],output[1]
            report["queries"][name]["count_pair"]=measure(count_pair,hits,checksum,field=None)
            if graph_mode:
                lib.p4_gpu_graph_close(graph)
    finally:
        if lib.p4_gpu_close(addr):
            raise RuntimeError("cuda close failed")
    Path(sys.argv[2]).write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    main()
