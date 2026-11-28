"""On-board stream test with dense hits, sparse hits, wrapping IDs and a partial last group."""
import json
from pathlib import Path
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fpga.export_ids import export_ids
from life_search import BITFILE, MOD, Query, witness


def check(bitfile=BITFILE):
    count = 24583
    dense = Query(first=MOD - 51, count=count, stride=127, period=0, min_pop=0)
    sparse = Query(first=17, count=903, stride=23, period=1)
    cases = [(dense, [(dense.first + i*dense.stride) % MOD for i in range(count)]),
             (sparse, [s for s in range(17, 17 + 903*23, 23) if witness(sparse, s) is not None])]
    with tempfile.TemporaryDirectory() as tmp:
        for n, (q, expected) in enumerate(cases):
            path = Path(tmp) / str(n)
            stats = export_ids(q, path, bitfile)
            received = [v for (v,) in struct.iter_unpack("<I", path.read_bytes())]
            assert stats["hits"] == len(expected) and received == expected
            try:
                export_ids(q, path, bitfile)
            except FileExistsError:
                pass
            else:
                raise AssertionError("existing file was replaced")
        path = Path(tmp) / "timeout"
        try:
            export_ids(Query(period=65535), path, bitfile, timeout=0.001)
        except TimeoutError:
            assert not path.exists() and not list(Path(tmp).glob("*.part"))
        else:
            raise AssertionError("long batch ignored timeout")
        after = export_ids(Query(first=99, count=1), path, bitfile)
        assert after["hits"] == 1
    return dict(result="pass", dense_ids=count, sparse_ids=len(cases[1][1]), abort_recovery=True)


if __name__ == "__main__":
    print(json.dumps(check(*sys.argv[1:])))
