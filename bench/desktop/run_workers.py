"""Time persistent Life-search workers, one engine and one workload at a time."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import time


# Counts independently observed on the board. Checksums sum IDs for each of
# the four southeast glider phases at all placements within the tested range.
EXPECTED = {(1 << 20, 0): (24, 4415796), (1 << 25, 5): (36, 141439284),
            (1 << 25, 256): (1599112, 26155588885306)}


def eligible_count(count, pop):
    if pop == 256:
        return count
    if pop == 0:
        return count-1
    # Count weight-five bit strings strictly below the exclusive ID bound.
    total, left = 0, 5
    for bit in reversed(range(count.bit_length())):
        if count & (1 << bit):
            if bit >= left:
                total += math.comb(bit, left)
            if left == 0:
                break
            left -= 1
    return total


def run_round(children):
    # Time dispatch through receipt of the last result. Parse outside this window.
    start = time.perf_counter_ns()
    for proc in children:
        proc.stdin.write(b"GO\n")
        proc.stdin.flush()
    lines = [p.stdout.readline() for p in children]
    wall = (time.perf_counter_ns() - start) * 1e-9
    if not all(lines):
        raise RuntimeError("worker exited before returning its shard: {}".format([p.poll() for p in children]))
    records = [json.loads(line) for line in lines]
    signature = (sum(r.get("eligible", r.get("evolved", 0)) for r in records),
                 sum(r["hits"] for r in records), sum(r["sum_ids"] for r in records))
    return signature, wall, max(r["worker_seconds"] for r in records)


def measure(binary, prefix, count, pop, workers, repeats, warmup_ms=0):
    env = dict(os.environ, LIFE_BENCH_PERSIST="1")
    children = []
    try:
        for shard in range(workers):
            args = [str(binary), *prefix, str(count), str(pop), str(shard), str(workers)]
            children.append(subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env))
        if any(p.stdout.readline().strip() != b"READY" for p in children):
            raise RuntimeError("worker did not complete its READY handshake")
        warmup_end = time.perf_counter_ns() + warmup_ms * 1000000
        signature, _, _ = run_round(children)
        warmup_rounds = 1
        expected = EXPECTED.get((count, pop))
        if signature[0] != eligible_count(count, pop) or (expected and signature[1:] != expected):
            raise RuntimeError("unexpected warm-up counts/checksum: {}".format(signature))
        while time.perf_counter_ns() < warmup_end:
            current, _, _ = run_round(children)
            if current != signature:
                raise RuntimeError("warm-up signature changed: {} != {}".format(current, signature))
            warmup_rounds += 1
        walls, maximums = [], []
        for _ in range(repeats):
            current, wall, longest = run_round(children)
            if current != signature:
                raise RuntimeError("nonreproducible worker result: {} != {}".format(current, signature))
            walls.append(wall)
            maximums.append(longest)
    finally:
        for p in children:
            try:
                p.stdin.close()
            except BrokenPipeError:
                pass
        for p in children:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            p.stdout.close()
    return dict(count=count, population=pop, workers=workers, warmup_rounds=warmup_rounds,
                eligible=signature[0],
                hits=signature[1], sum_ids=signature[2], wall_seconds=walls,
                max_worker_seconds=maximums, median_wall_seconds=median(walls),
                median_max_worker_seconds=median(maximums))


def job(value):
    try:
        n, mode = map(int, value.split(":"))
    except ValueError:
        raise argparse.ArgumentTypeError("expected COUNT:MODE")
    if not 1 <= n <= 1 << 25 or mode not in (0,5,256):
        raise argparse.ArgumentTypeError("expected count in 1..2^25 and mode 0, 5 or 256")
    return n, mode


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", required=True, type=Path)
    p.add_argument("--engine", required=True)
    p.add_argument("--prefix", choices=("quicklife","hashlife"))
    p.add_argument("--workers", nargs="+", type=int, default=[1,6,12])
    p.add_argument("--repeats", type=int, default=7)
    p.add_argument("--warmup-ms", type=int, default=0,
                   help="minimum wall-clock warm-up time in milliseconds, always at least one round")
    p.add_argument("--job", type=job, action="append", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.repeats <= 0 or min(args.workers) <= 0:
        p.error("workers and repeats must be positive")
    if args.warmup_ms < 0:
        p.error("warmup-ms must be nonnegative")
    binary = args.binary.resolve()
    prefix = [args.prefix] if args.prefix else []
    info = dict(engine=args.engine, binary=binary.name, sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
                prefix=prefix, measured_utc=datetime.now(timezone.utc).isoformat(),
                machine=platform.machine(), kernel=platform.release(), python=platform.python_version(),
                online_cpus=os.cpu_count(), warmup_ms=args.warmup_ms, repeats=args.repeats, results=[])
    if not args.warmup_ms:
        info["warmups"] = 1
    if hasattr(os, "sched_getaffinity"):
        info["allowed_cpus"] = sorted(os.sched_getaffinity(0))
    procinfo = Path("/proc/cpuinfo")
    if procinfo.exists():
        for line in procinfo.read_text().splitlines():
            if line.startswith("model name"):
                info["cpu_model"] = line.split(":",1)[1].strip()
                break
    args.out.parent.mkdir(parents=True, exist_ok=True)
    for count, pop in args.job:
        for workers in args.workers:
            record = measure(binary,prefix,count,pop,workers,args.repeats,args.warmup_ms)
            info["results"].append(record)
            print("{} {}:{} {} workers, median {:.6f} s, {} hits, checksum {}".format(
                args.engine,count,pop,workers,record["median_wall_seconds"],record["hits"],record["sum_ids"]),
                flush=True)
    tmp = args.out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(info, indent=2)+"\n")
    tmp.replace(args.out)


if __name__ == "__main__":
    main()
