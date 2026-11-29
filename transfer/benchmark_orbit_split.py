"""Compare split-domain and direct orbit searches on the same full censuses."""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import random
from statistics import median
from time import perf_counter

from transfer.benchmark import INT
from transfer.benchmark_orbit_pipe import cases as pipe_cases, oracle, region, template
from transfer.orbit_pipe import session as direct_session, BITFILE as DIRECT
from transfer.orbit_split import session as split_session, BITFILE as SPLIT, TERNARY_BITFILE
from transfer.benchmark_index import lookup_clock


def cases():
    base = pipe_cases()
    tests = {k: base[k] for k in ("int_still8", "int_p2_statorless8", "forbidden_halo", "full_u64_min", "scatter_dense")}
    tests.update({
        "int_still20": template(INT, 8, 8, 1, region(1,1,5,4), region(6,6,2,2)),
        "int_statorless20": template(INT, 8, 8, 2, region(1,2,5,4), s=True),
        "life_blinkers": template("B3/S23", 7, 4, 2, region(0,0,4,4)),
        "no_projection_survivors": template("B/S", 4, 4, 1, [(0,0)], [(3,3)]),
        "all_1024_per_half": template("B/S012345678", 8, 4, 1, region(0,0,5,4)),
        "one_free_empty": template("B/S", 1, 1, 2, [(0,0)], s=True),
    })
    rng = random.Random(207020)
    for i in range(8):
        w,h = rng.randrange(2,9),rng.randrange(2,9)
        pts = region(0,0,w,h)
        rng.shuffle(pts)
        n = min(len(pts),rng.randrange(3,13))
        tests["scatter_{}".format(i)] = template(
            (INT,"B3/S23","B1c2a/S02k","B/S012345678")[i%4],w,h,1+(i//2)%2,
            pts[:n],pts[n:n+i%5],s=i%4==3)
    return tests


def summarize(folder):
    refs=json.loads((folder/"orbit_split_oracle.json").read_text())
    sections={}
    for file in sorted(folder.glob("orbit_*20_*_r1.json")):
        prefix=file.name[:-8]
        group=prefix[len("orbit_"):]
        files=[prefix+"_r"+str(i)+".json" for i in (1,2,3)]
        runs=[json.loads((folder/f).read_text()) for f in files]
        for k,ref in refs.items():
            values=[run[k] for run in runs]
            for v in values:
                if ref["sha256"]!=v["sha256"] or any(v["answer"][key]!=x for key,x in ref["answer"].items()):
                    raise ValueError((file.name,k,"output mismatch"))
            row=sections.setdefault(k,dict(expected=ref["answer"],backends={}))
            if "tested_pairs" in values[0]["answer"]:
                pairs=values[0]["answer"]["list_sizes"]
                field="ternary_list_sizes" if group.startswith("ternary") else "list_sizes"
                if row.setdefault(field,pairs)!=pairs or any(v["answer"]["list_sizes"]!=pairs for v in values):
                    raise ValueError((k,"projection mismatch"))
            times=[v["median_us"] for v in values]
            row["backends"][group]=dict(median_us=median(times),process_medians_us=times,
                                        cycles=values[0]["answer"]["cycles"],files=files)
    if not sections:
        raise ValueError("no benchmark runs found")
    rust_files=sorted(folder.glob("orbit_ternary_rlifesrc_r*.json"))
    if rust_files:
        if len(rust_files)!=3:raise ValueError("expected three rlifesrc runs")
        rust_runs=[json.loads(f.read_text()) for f in rust_files]
        for k in rust_runs[0]:
            ref=refs[k]
            medians=[]
            for run in rust_runs:
                v=run[k]
                if v["sha256"]!=ref["sha256"]:raise ValueError(("rlifesrc",k,"template mismatch"))
                for r in [v["first"]]+v["samples"]:
                    if any(r[key]!=ref["answer"][key] for key in ("count","minimum")):
                        raise ValueError(("rlifesrc",k,"output mismatch"))
                medians.append(median(r["query_ns"]/1000 for r in v["samples"]))
            sections[k]["backends"]["rlifesrc"]=dict(median_us=median(medians),
                process_medians_us=medians,files=[f.name for f in rust_files])
    return sections


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    ap.add_argument("--reference",type=Path)
    ap.add_argument("--generate",action="store_true")
    ap.add_argument("--summarize",type=Path,help="Directory containing the oracle and three runs per backend")
    ap.add_argument("--library",type=Path)
    ap.add_argument("--workers",type=int,default=1)
    ap.add_argument("--bitfile",type=Path)
    ap.add_argument("--divider",type=int)
    modes=ap.add_mutually_exclusive_group()
    modes.add_argument("--direct",action="store_true")
    modes.add_argument("--ternary",action="store_true")
    ap.add_argument("--reverse",action="store_true")
    ap.add_argument("--repeats",type=int,default=15)
    ap.add_argument("--changing",action="store_true",help="Interleave different prepared templates and rule changes")
    a = ap.parse_args()
    if a.summarize:
        a.output.write_text(json.dumps(summarize(a.summarize),indent=2)+"\n")
        return
    queries = cases()
    digest = {k:hashlib.sha256(json.dumps(v,sort_keys=True).encode()).hexdigest() for k,v in queries.items()}
    if a.generate:
        answers = {k:dict(query=q,sha256=digest[k],answer=oracle(q)) for k,q in queries.items()}
        a.output.write_text(json.dumps(answers,indent=2)+"\n")
        return
    if not a.reference or a.repeats<1:
        ap.error("expected an oracle file and a positive repeat count")
    refs = json.loads(a.reference.read_text())
    bit = a.bitfile or (TERNARY_BITFILE if a.ternary else DIRECT if a.direct else SPLIT)
    result = {}
    with ExitStack() as stack:
        prepare = stack.enter_context((direct_session if a.direct else split_session)(
            bitfile=bit,library=a.library,workers=a.workers,**({"ternary":True} if a.ternary else {})))
        if a.divider is not None:
            if a.library:ap.error("--divider applies only to the board")
            stack.enter_context(lookup_clock(bit,a.divider))
        order = list(queries)
        if a.reverse:order.reverse()
        if a.changing:
            # The caller holds different prepared templates; only the first
            # four share a rule. Returning from the Life case forces a reload.
            order=["int_still8","int_p2_statorless8","int_still20","int_statorless20","life_blinkers"]
            if a.reverse:order.reverse()
            ready={}
            for k in order:
                if refs[k]["sha256"]!=digest[k]:raise ValueError("template changed: "+k)
                start=perf_counter();ready[k]=prepare(queries[k])
                result[k]=dict(prepare_us=(perf_counter()-start)*1e6,sha256=digest[k],samples_us=[])
            for i in range(a.repeats+1):
                for k in order:
                    start=perf_counter();out=ready[k]();dt=(perf_counter()-start)*1e6
                    if any(out[key]!=v for key,v in refs[k]["answer"].items()):raise RuntimeError((k,out))
                    if i:result[k]["samples_us"].append(dt)
                    else:result[k]["first_us"]=dt
                    result[k]["answer"]=out
            for v in result.values():v["median_us"]=median(v["samples_us"])
            a.output.write_text(json.dumps(dict(order=order,cases=result),indent=2)+"\n")
            return
        for k in order:
            if refs[k]["sha256"]!=digest[k]:raise ValueError("template changed: "+k)
            start=perf_counter()
            run=prepare(queries[k])
            prepare_us=(perf_counter()-start)*1e6
            samples=[]
            for _ in range(a.repeats+1):
                start=perf_counter()
                out=run()
                samples.append((perf_counter()-start)*1e6)
                if any(out[key]!=v for key,v in refs[k]["answer"].items()):raise RuntimeError((k,out,refs[k]))
            result[k]=dict(sha256=digest[k],answer=out,prepare_us=prepare_us,first_us=samples[0],
                           median_us=median(samples[1:]),samples_us=samples[1:])
            print(k,out["count"],round(result[k]["median_us"],2),flush=True)
    a.output.write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    main()
