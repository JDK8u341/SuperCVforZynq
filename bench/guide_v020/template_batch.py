"""Verify synchronous calls against 128 distinct templates per domain."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from transfer.benchmark_orbit_resident import distinct_workloads
from transfer.orbit_cubes import compiler_session, RESIDENT_BITFILE
from transfer.orbit_split import session as ternary_session, TERNARY_BITFILE


CASES = ("int_statorless20", "int_still20")
HERE = Path(__file__).resolve().parent
REFERENCE = HERE / "templates.json"


def measure_batches(cases, library, builder, repeats):
    results = {}
    start = perf_counter_ns()
    with compiler_session(library=library, bitfile=RESIDENT_BITFILE) as build:
        open_us = (perf_counter_ns() - start) / 1000
        for name in CASES:
            case = cases[name]
            pins = case["pins"]
            expected = [(p["on"], p["off"], p["count"], p["minimum"] or 0) for p in pins]
            assert len(set(p[:2] for p in expected)) == len(expected) == 128
            build_times, full_times, query_times = [], [], []
            # Rebuild per iteration. Rotate the masks to exercise fresh inputs each time.
            for i in range(repeats + 1):
                offset = i % len(expected)
                ordered = expected[offset:] + expected[:offset]
                start = perf_counter_ns()
                index = build(case["domain"], builder=builder)
                built = perf_counter_ns()
                inputs, submit = index.batch(len(ordered))
                for j, (on, off, _, _) in enumerate(ordered):
                    inputs[2*j], inputs[2*j+1] = on, off
                ready = perf_counter_ns()
                out = submit()
                end = perf_counter_ns()
                if list(out) != [v for p in ordered for v in p[2:]]:
                    raise ValueError((name, i, "batch mismatch"))
                if i:
                    build_times.append((built-start)/1000)
                    full_times.append((end-start)/1000)
                    query_times.append((end-ready)/1000)
            # Keep the last index, transfer buffers and GPU/DMA plan across calls.
            warm_times = []
            for i in range(repeats + 1):
                offset = i % len(expected)
                ordered = expected[offset:] + expected[:offset]
                for j, (on, off, _, _) in enumerate(ordered):
                    inputs[2*j], inputs[2*j+1] = on, off
                start = perf_counter_ns()
                out = submit()
                elapsed = (perf_counter_ns() - start)/1000
                if list(out) != [v for p in ordered for v in p[2:]]:
                    raise ValueError((name, i, "resident batch mismatch"))
                if i:
                    warm_times.append(elapsed)
            results[name] = dict(builder=index.stats["builder"], cubes=index.stats["cubes"],
                                 build_us=build_times, build_and_batch_us=full_times,
                                 first_batch_us=query_times, warm_batch_us=warm_times,
                                 median_warm_batch_us=median(warm_times),
                                 median_build_and_batch_us=median(full_times))
    return dict(session_open_us=open_us, cases=results)


def measure_single(cases, library, repeats):
    # Start timing from the parsed template, preparing a new request each round.
    results = {}
    start = perf_counter_ns()
    with ternary_session(library=library, bitfile=TERNARY_BITFILE, ternary=True) as prepare:
        open_us = (perf_counter_ns() - start) / 1000
        for name in CASES:
            row = cases[name]
            times = []
            for _ in range(repeats + 1):
                start = perf_counter_ns()
                ans = prepare(row["query"])()
                times.append((perf_counter_ns() - start)/1000)
                if any(ans[k] != v for k, v in row["answer"].items()):
                    raise ValueError((name, ans, row["answer"]))
            results[name] = dict(first_us=times[0], samples_us=times[1:], median_us=median(times[1:]))
    return dict(session_open_us=open_us, cases=results)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("generate", "batch", "single"))
    p.add_argument("output", type=Path)
    p.add_argument("--library", type=Path)
    p.add_argument("--builder", choices=("software", "capture"), default="software")
    p.add_argument("--repeats", type=int, default=15)
    a = p.parse_args()
    if a.repeats < 1:
        p.error("expected positive repeats")
    if a.mode == "generate":
        refs = HERE.parents[1] / "transfer/results/orbit_cubes_oracle.json"
        report = distinct_workloads(json.loads(refs.read_text()), CASES)
    else:
        refs = REFERENCE if a.mode == "batch" else HERE.parents[1] / "transfer/results/orbit_split_oracle.json"
        cases = json.loads(refs.read_text())
        if a.mode == "batch":
            report = measure_batches(cases, a.library, a.builder, a.repeats)
        else:
            report = measure_single(cases, a.library, a.repeats)
        canonical = json.dumps(cases, sort_keys=True, separators=(",", ":")).encode()
        report["reference_sha256"] = hashlib.sha256(canonical).hexdigest()
    a.output.write_bytes((json.dumps(report, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
