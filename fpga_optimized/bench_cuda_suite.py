"""Compare ordinal/quotient CUDA kernels with ordinary and graph submission."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import tempfile


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("dll",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--include-sieve",action="store_true",help="also measure the current PL candidate stream")
    args=p.parse_args()
    gpu=subprocess.check_output(["nvidia-smi","--query-gpu=name,driver_version,memory.total",
                                 "--format=csv,noheader"],text=True).strip()
    modes={"ordinal":[], "symmetry":["--symmetry"], "ordinal_graph":["--graph"],
           "symmetry_graph":["--symmetry","--graph"]}
    if args.include_sieve:
        modes["sieve_graph"]=["--sieve","--graph"]
    order=list(modes)+list(reversed(modes))
    report=dict(start_utc=datetime.now(timezone.utc).isoformat(),device=gpu,platform=platform.platform(),
                dll_sha256=hashlib.sha256(args.dll.read_bytes()).hexdigest(),order=order,runs={},summary={})
    with tempfile.TemporaryDirectory() as folder:
        for i,name in enumerate(order):
            path=Path(folder)/f"run{i}.json"
            subprocess.run([sys.executable,"-m","fpga_optimized.latency_cuda",str(args.dll.resolve()),
                            str(path),*modes[name]],check=True)
            result=json.loads(path.read_text())
            report["runs"].setdefault(name,[]).append(result)
            print(f"complete {i+1}/{len(order)} {name}",flush=True)
    for mode,runs in report["runs"].items():
        summary=report["summary"][mode]={}
        for name in runs[0]["queries"]:
            samples=[r["queries"][name] for r in runs]
            aggregate=summary[name]={}
            for label,key in (("dict","wall_seconds"),("native","native_seconds"),("pair","count_pair")):
                values=sorted(v for r in samples for v in (r[key]["wall_seconds"] if label=="pair" else r[key]))
                aggregate[label]={"n":len(values),"median_seconds":median(values),
                                  "p10_seconds":values[(len(values)-1)//10],
                                  "p90_seconds":values[(len(values)-1)*9//10]}
    report["finish_utc"]=datetime.now(timezone.utc).isoformat()
    args.output.write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    main()
