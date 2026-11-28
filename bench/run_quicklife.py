"""Wall-clock the two local ARM cores, with no per-pattern process launches."""
import argparse
import json
import subprocess
import time

p = argparse.ArgumentParser()
p.add_argument("binary")
p.add_argument("count", type=int)
p.add_argument("population", choices=(0, 5), type=int)
p.add_argument("--workers", type=int, choices=(1, 2), default=2)
a = p.parse_args()
start = time.perf_counter()
running = [subprocess.Popen([a.binary, str(a.count), str(a.population), str(i), str(a.workers)],
                            stdout=subprocess.PIPE) for i in range(a.workers)]
rows = []
for proc in running:
    output, _ = proc.communicate()
    if proc.returncode:
        raise SystemExit(proc.returncode)
    rows.append(json.loads(output))
wall = time.perf_counter() - start
print(json.dumps(dict(engine="Golly QuickLife", count=a.count, population=a.population,
                      workers=a.workers, hits=sum(r["hits"] for r in rows),
                      evolved=sum(r["eligible"] for r in rows), seconds=wall,
                      max_worker_seconds=max(r["worker_seconds"] for r in rows),
                      candidates_per_second=a.count / wall)))
