"""Verify distinct subtemplates against an independent census and time synchronous queries."""
import argparse
import json
import random
from pathlib import Path
from statistics import median
from time import perf_counter

from transfer.benchmark_orbit_pipe import cases as pipe_cases, oracle, region, template
from transfer.benchmark_orbit_split import cases as split_cases
from transfer.orbit_cubes import session
from transfer.orbit_pipe import encode


def domains():
    all_cases = split_cases()
    all_cases.update(pipe_cases())
    names = ("int_still8", "int_still20", "int_p2_statorless8", "int_statorless20", "life_blinkers",
             "known_orthogonal_c6", "life_p4_glider8", "p3_statorless8", "p4_statorless8",
             "opposite_shift", "full_u64_min", "all_1024_per_half")
    queries = {k:all_cases[k] for k in names}
    queries["identity64"] = template("B/S012345678",8,8,1,region(0,0,8,8))
    queries["survival_except8"] = template("B/S01234567",5,4,1,region(0,0,5,4))
    return queries


def subtemplates(q):
    _,mode,on,off,_ = encode(q)
    box = sum(((1<<(mode&15))-1)<<(8*y) for y in range((mode>>4)&15))
    bits = [1<<i for i in range(64) if box&(1<<i)]
    free = [b for b in bits if not b&(on|off)]
    rng = random.Random(267020)
    pins = [(0,0), (box,0), (0,box)]
    if on:pins.append((0,on&-on))
    if off:pins.append((off&-off,0))
    for _ in range(20):
        choose = rng.sample(free,rng.randrange(min(len(free),8)+1))
        a = sum(b for b in choose if rng.randrange(2))
        pins.append((a,sum(choose)^a))
    return list(dict.fromkeys(pins))


def generate():
    import numpy as np
    refs = {}
    for name,q in domains().items():
        rule,mode,on,off,_ = encode(q)
        box = sum(((1<<(mode&15))-1)<<(8*y) for y in range((mode>>4)&15))
        identity = rule=="B/S012345678"
        seeds = None if identity else np.array(oracle(q,witnesses=True),dtype=np.uint64)
        tests = []
        for a,b in subtemplates(q):
            fixed = on|a
            wild = box&~(on|off|a|b)
            size = 0 if (on&b)|(off&a) else 1 << bin(wild).count("1")
            if identity:
                count = max(0,size-int(not fixed))
                minimum = (fixed or (wild&-wild)) if count else None
            else:
                hits = seeds[((seeds & a)==a) & ((seeds & b)==0)]
                count = len(hits)
                minimum = int(hits.min()) if count else None
            tests.append(dict(on=a,off=b,count=count,minimum=minimum,candidates=size))
        refs[name] = dict(domain=q,reference="identity formula" if identity else "NumPy plane evolution",pins=tests)
        print(name,len(tests),flush=True)
    return refs


def measure(refs, library, repeats, reverse):
    results = {}
    items = list(refs.items())
    if reverse:items.reverse()
    for name,case in items:
        with session(case["domain"],library=library) as prepare:
            pins = case["pins"]
            start = perf_counter()
            runs = [prepare.masks(p["on"],p["off"]) for p in pins]
            prepare_us = (perf_counter()-start)*1e6/len(pins)
            record = dict(prepare.stats,first_query_us=None,prepare_pin_us=prepare_us,
                          pins=len(pins),cycles=None,samples_us=[],base_us=[])
            if library is None:
                from pynq import MMIO
                clocks=MMIO(0xf8000000,4096)
                word,pll=clocks.read(0x170),clocks.read(0x108)
                if (word>>4)&3:raise RuntimeError("FCLK is not sourced from IO PLL")
                record["clock_mhz"]=(100/3)*((pll>>12)&127)/(((word>>8)&63)*((word>>20)&63))
            order = list(range(len(pins)))
            for i in range(repeats+1):
                if i%2:order.reverse()
                for j in order:
                    start=perf_counter();a=runs[j]();dt=(perf_counter()-start)*1e6
                    if any(a[k]!=pins[j][k] for k in ("count","minimum","candidates")) or not a["exhaustive"]:
                        raise AssertionError((name,j,pins[j],a))
                    if not i and j==0:record["first_query_us"]=dt
                    if i:record["samples_us"].append(dt)
                    if i and j==0:record["base_us"].append(dt)
                    if j==0:record["cycles"]=a["cycles"]
            record["median_us"]=median(record["samples_us"])
            record["base_median_us"]=median(record["base_us"])
            if name=="int_statorless20":
                for length in (7,8,9,15,17,127,129,257):
                    inp,send=prepare.batch(length)
                    chosen=[pins[j%len(pins)] for j in range(length)]
                    for j,p in enumerate(chosen):inp[2*j],inp[2*j+1]=p["on"],p["off"]
                    expected=[n for p in chosen for n in (p["count"],p["minimum"] or 0)]
                    if list(send())!=expected:raise AssertionError(("batch boundary",length))
                    inp[-2]=inp[-1]=1
                    try:send()
                    except ValueError:pass
                    else:raise AssertionError("overlapping pins were accepted")
                    inp[-2],inp[-1]=chosen[-1]["on"],chosen[-1]["off"]
                    if list(send())!=expected:raise AssertionError("batch failed to recover")
            record["batch"]={}
            for n in (1,16,128):
                inputs,submit=prepare.batch(n)
                times=[]
                for epoch in range(repeats+1):
                    chosen=[pins[(j+epoch)%len(pins)] for j in range(n)]
                    for j,p in enumerate(chosen):
                        inputs[2*j],inputs[2*j+1]=p["on"],p["off"]
                    start=perf_counter();out=submit();dt=(perf_counter()-start)*1e6
                    if any(out[2*j]!=p["count"] or out[2*j+1]!=(p["minimum"] or 0) for j,p in enumerate(chosen)):
                        raise AssertionError((name,"batch",n,epoch))
                    if epoch:times.append(dt)
                record["batch"][str(n)]=dict(median_us=median(times),samples_us=times)
            results[name]=record
        print(name,record["cubes"],round(record["median_us"],2),flush=True)
    return results


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--generate",action="store_true")
    p.add_argument("--reference",type=Path)
    p.add_argument("--library",type=Path)
    p.add_argument("--summarize",type=Path,help="Combine three checked process runs per backend")
    p.add_argument("--reverse",action="store_true")
    p.add_argument("--repeats",type=int,default=15)
    a=p.parse_args()
    if a.summarize:
        folder=a.summarize
        refs=json.loads((folder/"orbit_cubes_oracle.json").read_text())
        data={k:dict(pins=len(v["pins"]),base_count=v["pins"][0]["count"],
                     base_minimum=v["pins"][0]["minimum"],backends={}) for k,v in refs.items()}
        for f in sorted(folder.glob("orbit_cubes_*_r1.json")):
            tag=f.stem[len("orbit_cubes_"):-3]
            files=[folder/("orbit_cubes_{}_r{}.json".format(tag,i)) for i in (1,2,3)]
            runs=[json.loads(x.read_text()) for x in files]
            for k,row in data.items():
                rs=[x[k] for x in runs]
                if any(x["pins"]!=row["pins"] or not x["samples_us"] for x in rs):
                    raise ValueError((tag,k,"inconsistent samples"))
                for key in ("cubes","nodes","projections","pairs"):
                    if any(row.setdefault(key,x[key])!=x[key] for x in rs):
                        raise ValueError((tag,k,key))
                summary={key:median(x[key] for x in rs) for key in
                         ("median_us","base_median_us","prepare_pin_us","compile_s","setup_s","first_query_us")}
                summary.update(cycles=rs[0]["cycles"],files=[x.name for x in files],
                               batch_us={n:median(x["batch"][n]["median_us"] for x in rs) for n in ("1","16","128")})
                if "clock_mhz" in rs[0]:summary["clock_mhz"]=rs[0]["clock_mhz"]
                row["backends"][tag]=summary
        if not all(x["backends"] for x in data.values()):raise ValueError("no benchmark runs")
    elif a.generate:data=generate()
    else:
        if not a.reference or a.repeats<1:p.error("supply an oracle and positive repeats")
        refs=json.loads(a.reference.read_text())
        if {k:v["domain"] for k,v in refs.items()}!=domains():raise ValueError("benchmark domain changed")
        data=measure(refs,a.library,a.repeats,a.reverse)
    a.output.write_text(json.dumps(data,separators=(",",":"))+"\n")


if __name__=="__main__":main()
