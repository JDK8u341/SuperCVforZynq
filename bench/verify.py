"""Board acceptance test. Run with PYNQ Python from the installed project."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bench.check_pl import check as check_pl
from bench.check_export import check as check_export
from general.search import search_general
from life_search import BITFILE


def verify():
    def run(*args):
        return subprocess.check_output(args, cwd=str(ROOT), text=True).strip()

    exact = str(ROOT / "exact" / "life-exact")
    stills = json.loads(run(exact, "--width", "8", "--height", "8", "--count-only"))
    assert stills["exhaustive"] and stills["solutions"] == 4782724
    spec = json.loads((ROOT / "general" / "gosper_recovery.json").read_text())
    gun = search_general(spec, limit=0, timeout=30)
    assert gun["exhaustive"] and gun["hits"] == 1
    return dict(
        measured_utc=datetime.now(timezone.utc).isoformat(),
        bitstream_sha256=hashlib.sha256(BITFILE.read_bytes()).hexdigest(),
        handoff_sha256=hashlib.sha256(BITFILE.with_suffix(".hwh").read_bytes()).hexdigest(),
        pl=check_pl(), export=check_export(), exact_8x8=stills, gosper_recovery=gun,
        exact_crosscheck=run(sys.executable, "exact/check.py", exact, "--extended").splitlines(),
        arm_crosscheck=run(sys.executable, "-m", "cpu.check"),
        sat_crosscheck=run(sys.executable, "-m", "general.check"),
    )


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
