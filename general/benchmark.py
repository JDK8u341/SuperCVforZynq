"""Compare verified full witness searches with the existing MiniSat path."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import statistics
import time

from general.search import search_general


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--solver")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--factors-only",action="store_true")
    args=p.parse_args()
    root=Path(__file__).resolve().parent
    report=dict(measured_utc=datetime.now(timezone.utc).isoformat(),machine=platform.machine(),
                kernel=platform.release(),python=platform.python_version(),cases={})
    if args.factors_only:
        # Any of the nine bits of a local 3x3 patch may change the observation.
        # Dead center requires three out of eight neighbors. Live center needs
        # two or three. There are 56 + 28 + 56 = 140 assignments per patch.
        centers=[(100*i,-75*i) for i in range(8)]
        q=dict(free=[(x+a,y+b) for x,y in centers for a in (-1,0,1) for b in (-1,0,1)],
               checkpoints=[dict(time=1,live=centers)])
        durations=[]
        for i in range(32):
            start=time.perf_counter()
            r=search_general(q,count_only=True)
            elapsed=time.perf_counter()-start
            assert r["hits"]==140**8 and r["exhaustive"] and r["factors"]==8
            assert r["factor_solves"]==1 and r["irrelevant_free"]==0
            if i: durations.append(elapsed)
        report["cases"]["eight_local_observations"]=dict(free_cells=72,hits=r["hits"],
            unique_factor_solves=r["factor_solves"],factors=r["factors"],wall_seconds=durations,
            median_seconds=statistics.median(durations))
        args.output.write_text(json.dumps(report,indent=2)+"\n")
        return
    for name in ("gosper_recovery","multitime_glider"):
        spec=json.loads((root/(name+".json")).read_text())
        expected=None
        rows={}
        for engine in ("sat","bitboard"):
            durations=[]
            repeats=3 if engine=="sat" else 11
            for index in range(repeats+1):
                start=time.perf_counter()
                r=search_general(spec,limit=0,timeout=120,engine=engine,solver=args.solver)
                elapsed=time.perf_counter()-start
                if not r["exhaustive"]:
                    raise RuntimeError((name,engine,r["stop"]))
                witnesses=sorted(sorted(tuple(pair) for pair in s["free_live"]) for s in r["solutions"])
                if expected is None:
                    expected=witnesses
                if witnesses!=expected or not all(s["verified"] for s in r["solutions"]):
                    raise RuntimeError("backend witness mismatch")
                if index:
                    durations.append(elapsed)
            rows[engine]=dict(wall_seconds=durations,median_seconds=statistics.median(durations))
        report["cases"][name]=dict(hits=len(expected),free_live=expected,runs=rows,
                                   speedup=rows["sat"]["median_seconds"]/rows["bitboard"]["median_seconds"])
        print(name,report["cases"][name]["speedup"],flush=True)
    # Local observations look at the whole causal cone. Forty-eight other
    # initial cells lie outside it and can take independent values.
    remote=[(10000+37*i,-2000) for i in range(48)]
    q=dict(fixed=[[0,0],[0,1],[1,0],[1,1]],free=[[2,0]]+remote,
           checkpoints=[dict(time=1,live=[[0,0]],dead=[[2,1]])])
    ref=search_general(dict(q,free=[[2,0]]),limit=0,engine="bitboard")
    durations=[]
    for i in range(12):
        start=time.perf_counter()
        r=search_general(q,count_only=True)
        elapsed=time.perf_counter()-start
        if not r["exhaustive"] or r["hits"]!=(ref["hits"]<<48) or r["irrelevant_free"]!=48:
            raise RuntimeError("causal cone count mismatch")
        if i: durations.append(elapsed)
    report["cases"]["local_49_free"]=dict(hits=r["hits"],tested=r["tested_assignments"],
                                           irrelevant=r["irrelevant_free"],wall_seconds=durations,
                                           median_seconds=statistics.median(durations))
    args.output.write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    main()
