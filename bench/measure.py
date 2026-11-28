"""Measure three feature queries on the board. Prints raw repeated timings as JSON."""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from life_search import BITFILE, MOD, Query, accelerator, run_batch


def measure(args):
    from cpu.native import search_cpu
    from fpga.export_ids import export_ids
    import pynq
    bitfile = args.bitfile.resolve()
    result = dict(measured_utc=datetime.now(timezone.utc).isoformat(),
                  machine=platform.machine(), kernel=platform.release(), pynq=pynq.__version__,
                  bitstream_sha256=hashlib.sha256(bitfile.read_bytes()).hexdigest(),
                  handoff_sha256=hashlib.sha256(bitfile.with_suffix(".hwh").read_bytes()).hexdigest(),
                  quicklife_source_commit="53bdb74e48cd0792f87a2e3e6a5bb0c5d7d5af0e",
                  repeats=args.repeats, queries={})
    queries = {
        "recurrence": Query(count=1 << 20, period=4, dx=1, dy=1),
        "five_cell_gliders": Query(count=MOD, period=4, dx=1, dy=1, min_pop=5, max_pop=5),
        "block_precursor": Query.from_dict(json.loads((ROOT / "examples/precursor.json").read_text())),
    }
    with accelerator(bitfile) as (device, mhz):
        for name, q in queries.items():
            sub = dict(query=asdict(q), fpga=[], arm=[], quicklife=[])
            totals = set()
            for _ in range(args.repeats):
                row = run_batch(device, q, mhz)
                totals.add(row["hits"])
                sub["fpga"].append(row)
                row = search_cpu(q, samples=0, workers=2)
                totals.add(row["hits"])
                sub["arm"].append(row)
                if args.quicklife and name != "block_precursor":
                    cmd = [sys.executable, str(ROOT / "bench" / "run_quicklife.py"),
                           str(args.quicklife), str(q.count), "5" if q.min_pop == 5 else "0"]
                    row = json.loads(subprocess.check_output(cmd))
                    totals.add(row["hits"])
                    sub["quicklife"].append(row)
            if len(totals) != 1:
                raise AssertionError(f"{name}: engine counts disagree {totals}")
            sub["median_fpga_seconds"] = statistics.median(r["batch_seconds"] for r in sub["fpga"])
            sub["median_arm_seconds"] = statistics.median(r["batch_seconds"] for r in sub["arm"])
            if sub["quicklife"]:
                sub["median_quicklife_seconds"] = statistics.median(r["seconds"] for r in sub["quicklife"])
                sub["median_quicklife_worker_seconds"] = statistics.median(
                    r["max_worker_seconds"] for r in sub["quicklife"])
            result["queries"][name] = sub
        if device.read(0xa0) & 2:
            q = Query.from_dict(json.loads((ROOT / "examples/blinker_precursors_256.json").read_text()))
            rows = [run_batch(device, q, mhz) for _ in range(args.repeats)]
            arm = search_cpu(q, samples=3, workers=2)
            assert all(r["hits"] == arm["hits"] for r in rows)
            examples = run_batch(device, q, mhz, sample_limit=3)
            assert [s["seed"] for s in examples] == [s["seed"] for s in arm["samples"]]
            result["long_transient"] = dict(query=asdict(q), fpga=rows,
                                            arm=arm, samples=examples)
    # Dense output also measures AXI acknowledgements and fsync on the project filesystem.
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        q = Query(count=1 << 20, period=0, min_pop=0)
        result["dense_export"] = []
        for i in range(args.repeats):
            path = Path(tmp) / f"hits-{i}.bin"
            row = export_ids(q, path, bitfile)
            with path.open("rb") as stream:
                assert int.from_bytes(stream.read(4), "little") == 0
                stream.seek(-4, 2)
                assert int.from_bytes(stream.read(4), "little") == q.count-1
            assert row["hits"] == q.count
            row.pop("file")
            result["dense_export"].append(row)
            path.unlink()
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bitfile", type=Path, default=BITFILE)
    ap.add_argument("--quicklife", type=Path)
    ap.add_argument("--repeats", type=int, default=3)
    print(json.dumps(measure(ap.parse_args()), indent=2))
