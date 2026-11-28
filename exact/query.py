"""Submit a bounded oscillator query to the native exact searcher."""
import argparse
import json
from pathlib import Path
import subprocess


def arguments(spec):
    flags = ("statorless", "tight", "connected", "symmetry_x", "any_period", "count_only")
    integers = ("width", "height", "period", "population", "min_pop", "max_pop", "limit", "max_nodes")
    if not isinstance(spec, dict):
        raise ValueError("exact query must be an object")
    unknown = spec.keys() - set(flags + integers + ("initial", "on", "off"))
    if unknown:
        raise ValueError("unknown exact feature: " + ", ".join(sorted(unknown)))
    argv = []
    for key in flags:
        if key in spec and type(spec[key]) is not bool:
            raise ValueError(key + " must be boolean")
        if spec.get(key):
            argv.append("--" + key.replace("_", "-"))
    settings = dict(spec)
    if "initial" in spec:
        rows = spec["initial"]
        if not isinstance(rows, list) or not rows or not all(isinstance(row,str) for row in rows):
            raise ValueError("initial must contain rows of '#', '.', '?'")
        width = settings.setdefault("width", len(rows[0]))
        height = settings.setdefault("height", len(rows))
        if len(rows) != height or any(len(row) != width or set(row)-set("#.?") for row in rows):
            raise ValueError("initial must be rectangular and match the specified dimensions")
        for y,row in enumerate(rows):
            for x,c in enumerate(row):
                if c != "?":
                    argv += ["--on" if c == "#" else "--off", f"{x},{y}"]
    if "width" not in settings or "height" not in settings:
        raise ValueError("specify width and height or provide initial rows")
    if "population" in settings and ("min_pop" in settings or "max_pop" in settings):
        raise ValueError("use either population or min_pop/max_pop")
    for key in integers:
        if key in settings:
            if type(settings[key]) is not int or settings[key] < 0:
                raise ValueError(key + " must be a nonnegative integer")
            argv += ["--" + key.replace("_", "-"), str(settings[key])]
    for key in ("on","off"):
        for cell in settings.get(key, []):
            if not isinstance(cell,(tuple,list)) or len(cell) != 2 or any(type(n) is not int or n<0 for n in cell):
                raise ValueError(key + " must contain [x,y] positions")
            argv += ["--"+key, "{},{}".format(*cell)]
    return argv


def search_exact(spec, binary=None):
    """Yield each match from the native searcher followed by its summary."""
    cmd = [str(binary or Path(__file__).with_name("life-exact")), *arguments(spec)]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as proc:
        try:
            for line in proc.stdout:
                yield json.loads(line)
            if proc.wait():
                raise subprocess.CalledProcessError(proc.returncode,cmd)
        finally:
            if proc.poll() is None:
                proc.terminate()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("query", type=Path)
    p.add_argument("--binary", type=Path)
    args = p.parse_args()
    try:
        for row in search_exact(json.loads(args.query.read_text()),args.binary):
            print(json.dumps(row),flush=True)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        p.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    main()
