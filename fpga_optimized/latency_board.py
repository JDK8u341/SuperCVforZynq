"""Run in the deployed project, with the PYNQ venv. Argument is a JSON output path."""
import json
from pathlib import Path
import platform
import statistics
import sys
import time
from life_search import Query
from fpga_optimized.latency import measure
from fpga_optimized.search import session, search

jobs=[("recurrence",Query(count=1<<20,period=4,dx=1,dy=1),24,4415796),
      ("five_cell_gliders",Query(period=4,dx=1,dy=1,min_pop=5,max_pop=5),36,141439284),
      ("dense_5x5",Query(period=4,dx=1,dy=1),36,141439284)]
out={"python":platform.python_version(),"queries":{}}
start=time.perf_counter_ns()
with session(force_download=True) as active:
    out["cold_session_including_download_seconds"]=(time.perf_counter_ns()-start)*1e-9
    out["lanes"],out["clock_mhz"]=active.lanes,active.mhz
    if not active.fast_module:
        raise RuntimeError("build CPython binding using fpga_optimized/build_arm.sh")
    for name,q,hits,checksum in jobs:
        qdata={}
        out["queries"][name]=qdata
        start=time.perf_counter_ns()
        call=active.prepare(q)
        qdata["prepare_seconds"]=(time.perf_counter_ns()-start)*1e-9
        qdata["prepared"]=measure(call,hits,checksum)
        qdata["count_pair"]=measure(active.prepare_count(q),hits,checksum,field=None)
        stats=call()
        qdata["active_cycles"]=stats["active_cycles"]
        qdata["evolved_candidates"]=stats["representatives"]
        qdata["run"]=measure(lambda:active.run(q),hits,checksum)
        # Sample retrieval includes fetching every ID and sparse replay.
        start=time.perf_counter_ns()
        samples=active.run(q,hits)["samples"]
        qdata["all_replayed_seconds"]=(time.perf_counter_ns()-start)*1e-9
        assert len(samples)==hits and sum(s["seed"] for s in samples)==checksum
for name,q,hits,checksum in jobs:
    times=[]
    for _ in range(5):
        start=time.perf_counter_ns()
        res=search(q)
        times.append((time.perf_counter_ns()-start)*1e-9)
        assert (res["hits"],res["sum_ids"])==(hits,checksum)
    out["queries"][name]["reopen_warm_bitfile_seconds"]=times
    out["queries"][name]["reopen_median_seconds"]=statistics.median(times)
Path(sys.argv[1]).write_text(json.dumps(out,indent=2)+"\n")
