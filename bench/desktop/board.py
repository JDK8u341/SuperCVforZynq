"""Run the matched FPGA workloads on the board with its PYNQ Python interpreter."""
import argparse
from array import array
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import statistics
import sys
import tempfile
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--steady-short", action="store_true",
                        help="run the two P4 counts 51 times after at least 250 ms of search warm-up each")
    args = parser.parse_args()
    sys.path.insert(0, str(args.project.resolve()))
    import pynq
    from fpga.export_ids import export_ids
    from life_search import BITFILE, MOD, Query, accelerator, run_batch, witness

    cases = [
        ("recurrence", Query(count=1 << 20, period=4, dx=1, dy=1), 9, 24),
        ("five_cell_gliders", Query(count=MOD, period=4, dx=1, dy=1, min_pop=5, max_pop=5), 9, 36),
        ("blinker_precursors_256", Query(count=MOD, transient=256, period=2,
                                         primitive=True, min_pop=3, max_pop=3), 5, 1599112),
    ]
    result = {
        "measured_utc": datetime.now(timezone.utc).isoformat(),
        "machine": platform.machine(), "kernel": platform.release(),
        "pynq": pynq.__version__, "python": platform.python_version(),
        "bitstream_sha256": hashlib.sha256(BITFILE.read_bytes()).hexdigest(),
        "handoff_sha256": hashlib.sha256(BITFILE.with_suffix(".hwh").read_bytes()).hexdigest(),
        "timing_scope": "Outer wall time around run_batch including MMIO configuration, "
                        "DONE and counters in a warmed accelerator context. ID export timed separately.",
        "queries": {},
    }
    if args.steady_short:
        cases = cases[:2]
        result.update(warmup_min_seconds=0.250, repeats=51, mode="steady-short")
        result["timing_scope"] = result["timing_scope"].replace(" ID export timed separately.", "")
    with accelerator(BITFILE) as (device, mhz):
        lanes = device.read(0x3c) & 255
        caps = device.read(0xa0)
        if lanes != 24 or caps & 3 != 3 or abs(mhz - 100) > 0.001:
            raise RuntimeError(f"unexpected board configuration {lanes}, {mhz}, caps={caps}")
        result.update(lanes=lanes, clock_mhz=mhz, capability_register=caps)
        for name, query, repeats, expected_hits in cases:
            groups = (query.count + lanes - 1) // lanes
            expected_cycles = 2 + groups * (4 + query.transient + max(0, query.period - 3))
            def timed_run():
                start = time.perf_counter_ns()
                row = run_batch(device, query, mhz)
                row["wall_seconds"] = (time.perf_counter_ns() - start) / 1e9
                if (row["processed"], row["hits"], row["active_cycles"]) != (
                        query.count, expected_hits, expected_cycles):
                    raise RuntimeError(f"count or cycle mismatch in {name}: {row}")
                return row

            warmup = timed_run()
            warm_seconds, warm_rounds = warmup["wall_seconds"], 1
            if args.steady_short:
                while warm_seconds < result["warmup_min_seconds"]:
                    warm_seconds += timed_run()["wall_seconds"]
                    warm_rounds += 1
                repeats = result["repeats"]
            measured = [timed_run() for _ in range(repeats)]
            walls = [r["wall_seconds"] for r in measured]
            record = {
                "query": asdict(query), "median_wall_seconds": statistics.median(walls),
                "kernel_seconds": expected_cycles / (mhz * 1e6),
            }
            if args.steady_short:
                record.update(warmup_rounds=warm_rounds, warmup_search_seconds=warm_seconds,
                              wall_seconds=walls, active_cycles=expected_cycles, hits=expected_hits)
            else:
                record.update(warmup=warmup, runs=measured)
            result["queries"][name] = record

    # export_ids acquires its own accelerator context. Exports are outside all
    # count timings and the temporary directory is cleaned up after verification.
    with tempfile.TemporaryDirectory(prefix="supercv-checksums-", dir="/tmp") as directory:
        for name, query, _, expected_hits in ([] if args.steady_short else cases):
            path = Path(directory) / (name + ".u32")
            stats = export_ids(query, path, BITFILE)
            ids = array("I")
            if ids.itemsize != 4 or path.stat().st_size != expected_hits * 4:
                raise RuntimeError(f"unexpected ID representation or length for {name}")
            with path.open("rb") as stream:
                ids.fromfile(stream, expected_hits)
            if sys.byteorder == "big":
                ids.byteswap()
            last = -1
            total = checksum = 0
            for seed in ids:
                if not last < seed < query.count:
                    raise RuntimeError(f"unsorted, duplicate or out-of-range ID {seed} in {name}")
                last = seed
                total += seed
                checksum ^= seed
            if stats["hits"] != expected_hits:
                raise RuntimeError(f"export count mismatch for {name}")
            replayed = list(ids) if expected_hits <= 36 else [ids[0], ids[len(ids)//2], ids[-1]]
            if any(witness(query, seed) is None for seed in replayed):
                raise RuntimeError(f"sparse reference rejected a witness in {name}")
            checks = {key: value for key, value in stats.items() if key != "file"}
            checks.update(sum_ids=total, xor_ids=checksum, replayed_ids=replayed)
            if expected_hits <= 36:
                checks["ids"] = list(ids)
            result["queries"][name]["export"] = checks

    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered)
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
