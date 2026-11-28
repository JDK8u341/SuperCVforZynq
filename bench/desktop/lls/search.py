"""Enumerate south-east P4 spaceships via stock Logic Life Search and PicoSAT."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def input_grid(width, height):
    """Shared t=0 and t=4 literals encode translation; all other cells follow B3/S23."""
    def cell(t, x, y):
        if t in (0, 4):
            shift = int(t == 4)
            sx, sy = x - 5 - shift, y - 5 - shift
            if 0 <= sx < width and 0 <= sy < height:
                return f"seed_{sy*5+sx}"
        elif 5-t <= x < 5+width+t and 5-t <= y < 5+height+t:
            return "*"
        return "0"
    return "\n\n".join("\n".join(",".join(cell(t,x,y) for x in range(16))
                                for y in range(16)) for t in range(5)) + "\n"


def parse_witnesses(output, width, height, pop):
    lines = [s.strip() for s in output.splitlines() if s.strip()]
    if not lines or lines.pop() != "Unsatisfiable":
        raise ValueError("LLS did not finish its all-solutions search with UNSAT")
    ids = []
    while lines:
        if lines.pop(0) != "Rule = B3/S23" or len(lines) < 18:
            raise ValueError("invalid LLS solution header or truncated CSV")
        cells = set()
        # SearchPattern adds one cell of background around the user grid.
        for y in range(18):
            row = [c.strip() for c in lines.pop(0).split(",")]
            if len(row) != 18 or set(row) - {"0","1"}:
                raise ValueError("expected an 18-cell resolved, padded CSV row")
            cells.update((x-1, y-1) for x, value in enumerate(row) if value == "1")
        if (not cells or (pop and len(cells) != pop) or
            any(not (5 <= x < 5+width and 5 <= y < 5+height) for x,y in cells)):
            raise ValueError("initial coordinates or population outside query")
        seed = sum(1 << ((y-5)*5 + x-5) for x,y in cells)
        target = {(x+1,y+1) for x,y in cells}
        for _ in range(4):
            counts = Counter((x+a,y+b) for x,y in cells
                             for a in (-1,0,1) for b in (-1,0,1) if a or b)
            cells = {c for c,v in counts.items() if v==3 or (v==2 and c in cells)}
        if cells != target or seed in ids:
            raise ValueError("duplicate seed or failed independent replay")
        ids.append(seed)
    return sorted(ids)


def search(args):
    width, height, pop = {"nonempty20": (5,4,0), "five25": (5,5,5),
                           "smoke": (3,3,5)}[args.case]
    start = time.monotonic()
    command = [sys.executable, str(args.lls), "--background", "vacuum", "-r", "B3/S23",
               "-p", "=5" if pop else ">=1", "-M", "1", "-S", "picosat",
               "-t", str(args.seconds), "--csv", "-v", "1", "-n"]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        output, errors = process.communicate(input_grid(width, height), timeout=args.seconds)
    except BaseException:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        raise
    if process.returncode:
        raise RuntimeError(f"LLS exit {process.returncode}: {errors}")
    ids = parse_witnesses(output, width, height, pop)
    return dict(case=args.case, hits=len(ids), sum_ids=sum(ids), seed_ids=ids,
                final_status="UNSAT", seconds=time.monotonic()-start)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=["smoke","nonempty20","five25"])
    parser.add_argument("--lls", type=Path, default=Path("/var/tmp/supercv-desktop-lls-stage/upstream/lls"))
    parser.add_argument("--seconds", type=int, default=180, help="whole search time budget")
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("seconds must be positive")
    print(json.dumps(search(args)))
