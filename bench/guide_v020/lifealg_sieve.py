"""Run the unchanged lifealg AVX23 four-step kernel on the PL sieve's candidates."""
import argparse
import ctypes as ct
import hashlib
import json
from pathlib import Path
from time import perf_counter

from fpga_optimized.latency import measure
from fpga_optimized.sieve import domains, subsets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, choices=(1, 4, 8, 16), default=1)
    args = parser.parse_args()
    lib = ct.CDLL(str(args.library.resolve()))
    lib.sieve_open.restype = ct.c_void_p
    lib.sieve_open.argtypes = [ct.c_int]
    lib.sieve_close.argtypes = [ct.c_void_p]
    lib.sieve_close.restype = None
    lib.sieve_search.argtypes = [ct.c_void_p, ct.POINTER(ct.c_uint32), ct.c_uint32, ct.POINTER(ct.c_uint64)]
    lib.sieve_search.restype = None
    engine = lib.sieve_open(args.workers)
    report = {"workers": args.workers,
              "binary_sha256": hashlib.sha256(args.library.read_bytes()).hexdigest(), "queries": {}}
    try:
        for name, height, pop, hits, checksum in (
            ("recurrence", 4, 0, 24, 4415796), ("five_cell_gliders", 5, 5, 36, 141439284)
        ):
            start = perf_counter()
            holes, prefixes = domains(height, 5, sparse=bool(pop))
            tails = subsets(holes)
            values = [p | t for p in prefixes for t in tails if not pop or (p | t).bit_count() == pop]
            ids = (ct.c_uint32 * len(values))(*values)
            output = (ct.c_uint64 * 2)()

            def search():
                lib.sieve_search(engine, ids, len(ids), output)
                return output[0], output[1]

            ready = perf_counter()
            report["queries"][name] = dict(
                prepare_seconds=ready - start, evolved_candidates=len(values),
                candidate_sha256=hashlib.sha256(bytes(ids)).hexdigest(),
                count_pair=measure(search, hits, checksum, field=None))
    finally:
        lib.sieve_close(engine)
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
