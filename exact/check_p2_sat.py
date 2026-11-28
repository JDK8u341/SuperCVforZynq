"""Independently enumerate all statorless P2s in a fixed box with MiniSat."""
import argparse
from itertools import combinations
import json
from pathlib import Path
import subprocess
import tempfile
import time

from check import step


def verify(size, solver):
    start = time.monotonic()
    area = size*size
    def var(t,x,y):
        return 1+t*area+y*size+x if 0 <= x < size and 0 <= y < size else 0

    clauses = [list(range(1,area+1))]
    for t in range(2):
        for y in range(-1,size+1):
            for x in range(-1,size+1):
                c, f = var(t,x,y), var(1-t,x,y)
                ns = [v for dy in (-1,0,1) for dx in (-1,0,1) if dx or dy
                      for v in [var(t,x+dx,y+dy)] if v]
                if f:
                    clauses.append([-c,-f])  # A and B have no common live site.
                    # A live future cell must be born from exactly three.
                    if len(ns)<3:
                        clauses.append([-f])
                    else:
                        clauses.extend([-f,*sub] for sub in combinations(ns,len(ns)-2))
                        clauses.extend([-f,*[-v for v in sub]] for sub in combinations(ns,4))
                # All births and survivals are compulsory, including births
                # just outside the box (where the future is forced dead).
                for n in (3,2):
                    if n == 2 and not c:
                        continue
                    for alive in combinations(ns,n):
                        clause = [-v if v in alive else v for v in ns]
                        if n == 2: clause.append(-c)
                        if f: clause.append(f)
                        clauses.append(clause)

    matches = []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        while True:
            cnf = path/"query.cnf"
            with cnf.open("w") as fp:
                fp.write(f"p cnf {2*area} {len(clauses)}\n")
                for clause in clauses:
                    fp.write(" ".join(map(str,clause)) + " 0\n")
            model = path/"model"
            run = subprocess.run([str(solver),"-verb=0",str(cnf),str(model)],stdout=subprocess.DEVNULL)
            if run.returncode == 20:
                break
            if run.returncode != 10:
                raise RuntimeError(f"MiniSat exited with {run.returncode}")
            bits = {int(v) for v in model.read_text().split()[1:] if int(v)>0}
            live = {(x,y) for y in range(size) for x in range(size) if var(0,x,y) in bits}
            other = step(live)
            assert live and not (live & other) and step(other) == live
            matches.append([sum(1<<x for x,cy in live if cy==y) for y in range(size)])
            clauses.append([-v if v in bits else v for v in range(1,area+1)])
    return dict(size=size, final_solver_status="UNSAT", rows=sorted(matches),
                solutions=len(matches), wall_seconds=time.monotonic()-start)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--size",type=int,default=8)
    p.add_argument("--solver",type=Path,default=Path(__file__).resolve().parents[1]/"general/vendor/minisat")
    args = p.parse_args()
    if args.size < 1: p.error("size must be positive")
    print(json.dumps(verify(args.size,args.solver),indent=2))
