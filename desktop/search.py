"""Reusable Conway Life search on desktop CPU and CUDA. Run with python -m desktop.search."""
import argparse
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

from exact.query import arguments, search_exact
from general.cuda import CUDAScanner, GPUBackend
from general.prepared import PreparedLocal, prepare_general
from general.search import parse, search_general
from life_search import Query, evolve

BIN = Path(__file__).resolve().with_name("bin")
WINDOWS = os.name == "nt"


def binary(name, library=False):
    if library:
        filename = name + ".dll" if WINDOWS else "lib" + name + ".so"
    else:
        filename = name + ".exe" if WINDOWS else name
    path = BIN / filename
    if not path.is_file():
        raise FileNotFoundError(f"{path} is missing. Build the requested backend in desktop first.")
    return path


def exact_payload(spec):
    """Translate the supported JSON features into the shared row/pinned kernel."""
    width, height = spec.get("width"), spec.get("height")
    template = spec.get("initial")
    if template:
        width, height = len(template[0]), len(template)
    period, statorless = spec.get("period", 1), spec.get("statorless", False)
    if not (1 <= width <= 28 and 1 <= height <= 128 and 1 <= period <= 64):
        raise ValueError("exact supports width 1..28, height 1..128 and period 1..64")
    if statorless and period == 1:
        raise ValueError("statorless requires a period of at least 2")

    extra = ("tight", "connected", "symmetry_x", "any_period", "max_nodes")
    if any(spec.get(key) for key in extra) or any(key in spec for key in ("population", "min_pop", "max_pop")):
        return None
    pins = [0] * height
    fixed, dead = (set(map(tuple, spec.get(k, ()))) for k in ("on", "off"))
    if template:
        fixed.update((x, y) for y, row in enumerate(template) for x, cell in enumerate(row) if cell == "#")
        dead.update((x, y) for y, row in enumerate(template) for x, cell in enumerate(row) if cell == ".")
    if fixed & dead or any(x >= width or y >= height for x, y in fixed | dead):
        raise ValueError("contradictory or out-of-box initial pins")

    if fixed or dead:
        if height > 16 or width * height - len(fixed) - len(dead) > 16:
            return None
        free = [i for i in range(width * height) if (i % width, i // width) not in fixed | dead]
        for x, y in fixed:
            pins[y] |= 1 << x
        payload = [width, height, period, int(statorless), len(free), *pins, *free]

        def decode(number):
            rows = pins.copy()
            for index, pos in enumerate(free):
                if number >> index & 1:
                    rows[pos // width] |= 1 << (pos % width)
            return rows
    else:
        if width > 8 or height > 16 or width * height > 64 or period > 2:
            return None
        transfer = spec.get("count_only", False) and (
            period == 1 and height <= 8 or period == 2 and not statorless and width <= 5 and height <= 10
        )
        if period == 2 and not statorless and not transfer and width * height > 36:
            return None
        payload = [width, height, period, int(statorless), -2 if transfer else -1]

        def decode(number):
            return [(number >> (width * y)) & ((1 << width) - 1) for y in range(height)]

    return payload, decode


def verify_exact(rows, width, period, statorless):
    seed = {(x, y) for y, row in enumerate(rows) for x in range(width) if row >> x & 1}
    state = seed
    permanent = seed.copy()
    for t in range(1, period + 1):
        state = evolve(state)
        if (state == seed) != (t == period) or any(
                not (0 <= x < width and 0 <= y < len(rows)) for x, y in state):
            raise RuntimeError("independent Life replay rejected the oscillator")
        permanent.intersection_update(state)
    if statorless and permanent:
        raise RuntimeError("independent Life replay found permanent live cells")


@contextmanager
def exact_session(backend):
    """Keep the compact oscillator worker and its CUDA context alive."""
    with subprocess.Popen([str(binary("exact-" + backend))], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as proc:
        try:
            if proc.stdout.readline().strip() != "READY":
                raise RuntimeError("oscillator worker failed to initialize")
            yield proc
        finally:
            proc.stdin.close()
            proc.wait()


def exact(spec, backend, timeout=None, *, session=None):
    arguments(spec)
    if spec.get("count_only") and spec.get("limit"):
        raise ValueError("a complete count cannot be combined with a witness limit")
    request = exact_payload(spec)
    if request is None:
        if backend == "cuda":
            raise ValueError("query exceeds CUDA exact limits or uses additional filters. Use --backend ryzen.")
        if timeout is not None or session is not None:
            raise ValueError("use the Ryzen native limits in the exact JSON: limit or max_nodes")
        return search_exact(spec, binary=binary("life-exact"))

    payload, decode = request
    start = time.perf_counter()
    command = " ".join(map(str, payload)) + "\n"
    if session is None:
        process = subprocess.run([str(binary("exact-" + backend))], input=command, text=True,
                                 capture_output=True, timeout=timeout, check=True)
        ready, reply = process.stdout.splitlines()
        if ready != "READY":
            raise RuntimeError("invalid oscillator worker reply")
    else:
        if timeout is not None:
            raise ValueError("timeout is for single exact requests")
        expected_worker = str(binary("exact-" + backend))
        if session.args != [expected_worker]:
            raise ValueError("exact session backend does not match this query")
        session.stdin.write(command)
        session.stdin.flush()
        reply = session.stdout.readline()
        if not reply:
            raise RuntimeError("oscillator worker stopped before returning a result")
    fields = reply.split()
    count_only = spec.get("count_only", False)
    matches = []
    if fields[0] == "COUNT":
        if not count_only:
            raise RuntimeError("oscillator worker omitted the requested witnesses")
        total = int(fields[1])
    else:
        total = int(fields[0])
        ids = sorted(map(int, fields[2:]))
        if len(ids) != total or len(set(ids)) != total:
            raise RuntimeError("invalid oscillator witness count")
        if not count_only:
            width, height, period = payload[:3]
            limit = spec.get("limit", 0)
            for number in ids[:limit or None]:
                rows = decode(number)
                verify_exact(rows, width, period, spec.get("statorless", False))
                matches.append(dict(type="match", width=width, height=height, tested_period=period,
                                    population=sum(bin(row).count("1") for row in rows), rows=rows))
    exhaustive = count_only or len(matches) == total
    matches.append(dict(type="summary", solutions=total if exhaustive else len(matches),
                        exhaustive=exhaustive, stop="complete" if exhaustive else "limit",
                        engine=backend + "-exact", seconds=time.perf_counter() - start))
    return matches


def seed(spec, backend, samples, workers, timeout):
    q = Query.from_dict(spec)
    if backend == "cuda":
        if samples:
            raise ValueError("CUDA seed search returns count and checksum. Use Ryzen or PYNQ for samples.")
        if timeout is not None:
            raise ValueError("timeout is unavailable for CUDA seed search")
        from desktop.seed_cuda import count_seed
        return count_seed(q, binary("seed-cuda", library=True))
    from cpu.native import search_cpu
    if not samples and q == Query(count=q.count, transient=q.transient, period=2,
                                  primitive=True, min_pop=3, max_pop=3):
        env = dict(os.environ, OMP_NUM_THREADS=str(workers))
        result = json.loads(subprocess.check_output([str(binary("precursor-ryzen")),
                            str(q.count), str(q.transient)], env=env, timeout=timeout))
        result.update(engine="ryzen-d4", exhaustive=True)
        return result
    if timeout is not None:
        raise ValueError("timeout is available for the Ryzen D4 precursor or general query")
    result = search_cpu(q, samples, workers, binary("life-cpu", library=True))
    result.update(exhaustive=True)
    return result


def local_counts(spec, backend, masks):
    if not isinstance(masks, list) or not masks:
        raise ValueError("the masks file must contain a nonempty JSON array of integers")
    plan = prepare_general(spec, backend=GPUBackend(binary("general-cuda", library=True))
                           if backend == "cuda" else None)
    if not isinstance(plan, PreparedLocal):
        raise ValueError("local batching requires independent generation-one observations")
    if any(type(mask) is not int or not 0 <= mask < 1 << len(plan.sites) for mask in masks):
        raise ValueError("each mask must fit the prepared observation sites")
    # Each native buffer holds at most 16 MB of exact integer replies.
    words = len(parse(spec)[1]) // 32 + 1
    chunk_size = min(len(masks), 65536, 4_000_000 // words)
    if not chunk_size:
        raise ValueError("a single packed count exceeds the native batch capacity")
    batch = plan.batch(chunk_size)
    counts = []
    for first in range(0, len(masks), chunk_size):
        chunk = masks[first:first + chunk_size]
        batch.templates[:len(chunk)] = chunk
        batch.run()
        counts.extend(batch.value(i) for i in range(len(chunk)))
    return dict(sites=plan.sites, masks=masks, counts=counts, engine=backend, exhaustive=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("exact", "general", "seed", "local"))
    parser.add_argument("query", type=Path)
    parser.add_argument("--backend", choices=("ryzen", "cuda"), required=True)
    parser.add_argument("--count-only", action="store_true", help="count exact or general matches")
    parser.add_argument("--limit", type=int, help="maximum exact/general witnesses (0 = all)")
    parser.add_argument("--samples", type=int, default=0, help="Ryzen seed witnesses")
    parser.add_argument("--workers", type=int, default=min(16, os.cpu_count() or 1), help="Ryzen seed threads")
    parser.add_argument("--timeout", type=float, help="seconds for general queries, select seed or exact searches")
    parser.add_argument("--solver", help="MiniSat executable for Ryzen general SAT searches")
    parser.add_argument("--masks", type=Path, help="JSON integer array for local queries")
    args = parser.parse_args()
    try:
        if args.limit is not None and (args.limit < 0 or args.kind not in ("exact", "general") or args.count_only):
            raise ValueError("--limit requires an exact/general witness query and a nonnegative value")
        if args.timeout is not None and (not math.isfinite(args.timeout) or args.timeout <= 0):
            raise ValueError("--timeout must be positive and finite")
        if args.samples < 0 or args.workers < 1 or (args.samples and args.kind != "seed"):
            raise ValueError("--samples requires seed search; --workers must be positive")
        if args.solver and (args.kind != "general" or args.backend != "ryzen"):
            raise ValueError("--solver requires Ryzen general search")
        if (args.masks is not None) != (args.kind == "local"):
            raise ValueError("--masks is required only for local queries")
        if args.count_only and args.kind not in ("exact", "general"):
            raise ValueError("--count-only is used with exact or general queries")
        spec = json.loads(args.query.read_text(encoding="utf-8-sig"))
        if args.kind == "exact":
            if args.count_only:
                spec = dict(spec, count_only=True, limit=0)
            if args.limit is not None:
                spec = dict(spec, limit=args.limit)
            for row in exact(spec, args.backend, args.timeout):
                print(json.dumps(row), flush=True)
            return
        if args.kind == "general":
            scanner = (CUDAScanner(binary("general-cuda", library=True)) if args.backend == "cuda" else None)
            result = search_general(spec, limit=0 if args.limit is None else args.limit, timeout=args.timeout,
                                    solver=args.solver, scanner=scanner, count_only=args.count_only)
            result["backend"] = args.backend
        elif args.kind == "seed":
            result = seed(spec, args.backend, args.samples, args.workers, args.timeout)
        else:
            if args.timeout is not None:
                raise ValueError("--timeout is unavailable for local batches")
            masks = json.loads(args.masks.read_text(encoding="utf-8-sig"))
            result = local_counts(spec, args.backend, masks)
        print(json.dumps(result, indent=2))
    except subprocess.CalledProcessError as exc:
        parser.exit(2, (exc.stderr or str(exc)).strip() + "\n")
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    main()
