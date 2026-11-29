"""Check benchmark identities and print microsecond medians from the saved samples."""
import hashlib
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
DOMAINS = ("int_statorless20", "int_still20")
JOBS = ("recurrence", "five_cell_gliders")
P4 = ((24, 4415796, 55712), (36, 141439284, 1541))


def read(path):
    return json.loads(path.read_bytes())


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def single(name):
    return read(RESULTS / (name + ".json"))


def three(name):
    return [single(name + suffix) for suffix in ("", "_r2", "_r3")]


def pairs(samples, length):
    assert len(samples) == length and min(samples) > 0
    return median(samples)


def main():
    print("P4 | query wall, us | 5x4, five live")
    for name in ("p4_pl", "p4_cuda_sieve", "p4_lifealg_sieve", "p4_lifealg_sieve_4",
                 "p4_lifealg_sieve_8", "p4_lifealg_sieve_16"):
        runs = three(name)
        timings = []
        for job, (hits, checksum, evolved) in zip(JOBS, P4):
            medians = []
            for run in runs:
                row = run["queries"][job]
                count = row["count_pair"]
                assert (count["hits"], count["sum_ids"], row["evolved_candidates"]) == (hits, checksum, evolved)
                medians.append(pairs(count["wall_seconds"], 51) * 1e6)
            timings.append(medians)
        print(name, [round(median(x), 3) for x in timings], "runs", timings)
    for name in ("p4_pl", "p4_cuda_sieve"):
        times = []
        for run in three(name):
            q = run["queries"]["dense_5x5"]
            r = q["count_pair"]
            assert (r["hits"], r["sum_ids"], q["evolved_candidates"]) == (36, 141439284, 2546944)
            times.append(pairs(r["wall_seconds"], 51)*1e6)
        print(name, "dense 5x5", median(times))
    for name in ("p4_lifealg_windows", "p4_lifealg", "p4_lifelib", "p4_quicklife", "p4_hashlife"):
        rows = single(name)["results"]
        values = []
        for pop, (hits, checksum, _) in zip((0, 5), P4):
            case = [r for r in rows if r["population"] == pop]
            assert len(case) == 2
            for r in case:
                assert (r["hits"], r["sum_ids"], r["eligible"]) == (hits, checksum, 53130 if pop else 1048575)
            values.append(min(pairs(r["wall_seconds"], 15) * 1e6 for r in case))
        print(name, values)
    for case, (hits, checksum, _) in zip(("nonempty20", "five25"), P4):
        rows = [r for r in single("p4_lls") if r["case"] == case]
        assert all(r["final_status"] == "UNSAT" and r["seed_ids"] == rows[0]["seed_ids"]
                   and len(set(r["seed_ids"])) == hits and sum(r["seed_ids"]) == checksum
                   and (r["hits"], r["sum_ids"]) == (hits, checksum) for r in rows)
        print("LLS seconds", case, pairs([r["seconds"] for r in rows], 3))
    oracle = read(HERE.parents[1] / "transfer/results/orbit_split_oracle.json")
    expected = read(HERE / "templates.json")
    for name in ("pl", "ryzen", "cuda", "rlifesrc"):
        scan = single("ternary_" + name)
        for k in DOMAINS:
            r = scan[k]
            assert r["sha256"] == oracle[k]["sha256"]
            if name == "rlifesrc":
                assert all(all(s[f] == oracle[k]["answer"][f] for f in ("count", "minimum"))
                           for s in [r["first"], *r["samples"]])
                print(name, k, "setup+solve and solve only", *[
                    pairs([s[f]/1000 for s in r["samples"]], 15) for f in ("query_ns", "search_reduction_ns")])
            else:
                assert all(r["answer"][f] == v for f, v in oracle[k]["answer"].items())
                fresh = single("fresh_" + name)
                assert fresh["reference_sha256"] == digest(oracle)
                print(name, k, "prepared and fresh", pairs(r["samples_us"], 15),
                      pairs(fresh["cases"][k]["samples_us"], 15))
    for k in DOMAINS:
        pins = expected[k]["pins"]
        assert expected[k]["domain"] == oracle[k]["query"]
        assert len(set((p["on"], p["off"]) for p in pins)) == len(pins) == 128
        for name in ("pl", "pl_capture", "ryzen", "cuda", "rlifesrc"):
            builds, warm = [], []
            for run in three("batch_" + name):
                if name == "rlifesrc":
                    assert all(r["seeds"] == oracle[k]["answer"]["count"] for r in run[k]["rebuild"])
                    builds.append(pairs([r["build_and_batch_ns"]/1000 for r in run[k]["rebuild"]], 15))
                    warm.append(pairs([t/1000 for t in run[k]["warm_batch_ns"]], 15))
                else:
                    assert run["reference_sha256"] == digest(expected)
                    builds.append(pairs(run["cases"][k]["build_and_batch_us"], 15))
                    warm.append(pairs(run["cases"][k]["warm_batch_us"], 15))
            print("128", k, name, "build+first", median(builds), "warm", median(warm), warm)


if __name__ == "__main__":
    main()
