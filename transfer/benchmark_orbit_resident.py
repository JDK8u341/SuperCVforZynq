"""Time the first answer, complete index build, and subsequent changing-template queries."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import random
from pathlib import Path
from statistics import median
from time import perf_counter

from exact.query import expand_initial
from transfer.orbit_cubes import compiler_session, RESIDENT_BITFILE
from transfer.orbit_pipe import session as pipeline,encode
from transfer.benchmark_orbit_pipe import oracle
from transfer.orbit_split import session as split_session


def with_pins(domain, pins):
    q=expand_initial(domain)
    for key in ("on","off"):
        q[key]=list(q.get(key,()))+[[i%8,i//8] for i in range(64) if pins[key]>>i&1]
    return q


def check(record, ref):
    if not record["exhaustive"] or any(record[k]!=ref[k] for k in ("count","minimum","candidates")):
        raise AssertionError((record,ref))


def distinct_workloads(refs, names=("int_statorless20","known_orthogonal_c6")):
    workloads={}
    for k in names:
        domain=refs[k]["domain"]
        hits=oracle(domain,witnesses=True)
        _,mode,on,off,size=encode(domain)
        free=[1<<(8*y+x) for y in range((mode>>4)&15) for x in range(mode&15)
              if not ((on|off)>>(8*y+x))&1]
        rng=random.Random(27020)
        pins=[];seen=set()
        while len(pins)<128:
            bits=rng.sample(free,rng.randrange(1,8))
            a=sum(b for b in bits if rng.randrange(2));b=sum(bits)^a
            if (a,b) in seen:continue
            seen.add((a,b))
            viable=[s for s in hits if s&a==a and not s&b]
            pins.append(dict(on=a,off=b,count=len(viable),minimum=min(viable,default=None),
                             candidates=size>>len(bits)))
        workloads[k]=dict(domain=domain,pins=pins)
    return workloads


def compare_sequence(workloads,library,builder,repeats,bitfile=None):
    # All backends receive the same JSON domain and additional coordinate
    # lists. Include construction, pin parsing, computation and synchronous
    # result materialization at each prefix. Verify after the timer stops.
    direct=builder in ("scan","ternary")
    data={}
    with ExitStack() as stack:
        if builder=="scan":prepare=stack.enter_context(pipeline(library=library))
        elif builder=="ternary":prepare=stack.enter_context(split_session(library=library,ternary=True))
        else:build=stack.enter_context(compiler_session(library=library,bitfile=bitfile or RESIDENT_BITFILE))
        for k,case in workloads.items():
            domain,pins=case["domain"],case["pins"]
            if builder=="ternary" and domain["period"]>2:continue
            def coordinates(mask):
                return [[i%8,i//8] for i in range(64) if mask>>i&1]
            extras=[dict(on=coordinates(p["on"]),off=coordinates(p["off"])) for p in pins]
            marks=(1,2,4,8,16,32,64,128)
            times={n:[] for n in marks}
            for rep in range(repeats+1):
                answers=[]
                start=perf_counter()
                if not direct:index=build(domain,builder=builder)
                for i,extra in enumerate(extras,1):
                    if direct:
                        q=dict(domain)
                        for key in ("on","off"):q[key]=list(domain.get(key,()))+extra[key]
                        result=prepare(q)()
                    else:result=index.query(extra)
                    answers.append(result)
                    if i in times and rep:times[i].append((perf_counter()-start)*1e6)
                for answer,p in zip(answers,pins):check(answer,p)
            data[k]=dict(samples_us=times,median_us={n:median(t) for n,t in times.items()},
                         nonempty=sum(bool(p["count"]) for p in pins))
    return data


def boundaries(library,bitfile=None):
    q=dict(initial=["#????","?????","?????"],rule="B/S012345678")
    with compiler_session(library=library,bitfile=bitfile or RESIDENT_BITFILE) as build:
        for method in ("capture-direct","capture-split"):
            exact=build(q,builder=method)
            task=exact({})
            assert exact.stats["cubes"]==16384 and task()["count"]==16384 and task()["minimum"]==1
            inputs,batch=exact.batch(129)
            inputs[0]=2
            assert list(batch())[:4]==[8192,3,16384,1]
            overflow=dict(q,initial=["?????"]*3)
            try:build(overflow,builder=method)
            except RuntimeError as e:
                if "16384-witness" not in str(e):raise
            else:raise AssertionError("overflow accepted")
            for old in (task,batch):
                try:old()
                except RuntimeError:pass
                else:raise AssertionError("stale index accepted")
            recovered=build(overflow,builder="capture")
            assert recovered({})()["count"]==32767 and recovered.stats["cubes"]==1
        high=dict(rule="B/S012345678",initial=["........"]*7+[".......#"])
        assert build(high,builder="capture-direct")({})()["minimum"]==1<<63
        assert build(dict(initial=["#"],rule="B/S"),builder="capture-split")({})()["count"]==0
        try:build(q,builder="capture-direct",max_nodes=1)
        except RuntimeError:pass
        else:raise AssertionError("capture budget exceeded")
    return dict(exact_capacity=16384,overflow_count=32767,checked_batch=129,highest_bit=1<<63)


def run(refs,library,builder,reverse,repeat,bitfile=None):
    direct=builder in ("scan","ternary")
    order=list(refs)
    if reverse:order.reverse()
    if direct:
        order=[k for k in order if refs[k]["pins"][0]["candidates"]<=1<<20 and
               (builder=="scan" or refs[k]["domain"]["period"]<=2 and not any(refs[k]["domain"]["displacement"]))]
    result={}
    start=perf_counter()
    with ExitStack() as stack:
        if builder=="scan":prepare=stack.enter_context(pipeline(library=library))
        elif builder=="ternary":prepare=stack.enter_context(split_session(library=library,ternary=True))
        else:build=stack.enter_context(compiler_session(library=library,bitfile=bitfile or RESIDENT_BITFILE))
        open_ms=(perf_counter()-start)*1000
        for k in order:
            case=refs[k];domain=case["domain"];pins=case["pins"]
            first_us=[];build_us=[];query_us=[];prepare_us=[]
            compatible_times=[]
            valid=[p for p in pins if p["candidates"]]
            for i in range(repeat+1):
                start=perf_counter()
                if direct:task=prepare(domain)
                else:
                    index=build(domain,builder=builder)
                    task=index.masks(0,0)
                prepared=perf_counter()
                out=task()
                done=perf_counter()
                check(out,pins[0])
                if not i:cold_us=(done-start)*1e6
                if i:first_us.append((done-start)*1e6);build_us.append((prepared-start)*1e6)
                order_pins=valid if direct else pins
                for p in order_pins if i%2==0 else reversed(order_pins):
                    # Existing exhaustive solvers time from a canonical pinned
                    # query, the compiled index accepts a pair of integer masks.
                    if direct:spec=with_pins(domain,p)
                    t=perf_counter()
                    query=prepare(spec) if direct else index.masks(p["on"],p["off"])
                    t1=perf_counter()
                    answer=query()
                    t2=perf_counter()
                    check(answer,p)
                    if i:
                        query_us.append((t2-t1)*1e6)
                        prepare_us.append((t2-t)*1e6)
                        if p["candidates"]:compatible_times.append((t2-t1)*1e6)
            result[k]=dict(first_us=first_us,initial_domain_us=cold_us,build_us=build_us,query_us=query_us,
                           prepare_and_query_us=prepare_us,pins=len(pins),timed_pins=len(order_pins),
                           compatible_query_us=median(compatible_times),
                           count=out["count"],minimum=out["minimum"],stats=None if direct else index.stats,
                           domain_sha256=hashlib.sha256(json.dumps(domain,sort_keys=True).encode()).hexdigest())
            print(k,round(median(first_us),1),round(median(query_us),1),flush=True)
    return dict(open_ms=open_ms,builder=builder,cases=result)


def summarize(folder):
    out={}
    for first in sorted(folder.glob("resident_*_r1.json")):
        name=first.stem[len("resident_"):-3]
        files=[folder/("resident_{}_r{}.json".format(name,i)) for i in (1,2,3)]
        runs=[json.loads(f.read_text()) for f in files]
        for k in runs[0]["cases"]:
            records=[s["cases"][k] for s in runs]
            e=out.setdefault(k,dict(backends={}))
            for field in ("count","minimum","domain_sha256"):
                if any(e.setdefault(field,v[field])!=v[field] for v in records):raise ValueError((k,field))
            data={field:median(median(x[field]) for x in records)
                  for field in ("first_us","build_us","query_us","prepare_and_query_us")}
            data.update(files=[f.name for f in files],stats=records[0]["stats"],timed_pins=records[0]["timed_pins"],
                        open_ms=median(r["open_ms"] for r in runs),
                        compatible_query_us=median(r["compatible_query_us"] for r in records),
                        initial_domain_us=median(r["initial_domain_us"] for r in records))
            e["backends"][name]=data
    if not out:raise ValueError("missing runs")
    sequences=sorted(folder.glob("orbit_sequence_*_r1.json"))
    if sequences:
        oracle=json.loads((folder/"resident_sequence_oracle.json").read_text())
        for first in sequences:
            name=first.stem[len("orbit_sequence_"):-3]
            files=[folder/f"orbit_sequence_{name}_r{i}.json" for i in (1,2,3)]
            runs=[json.loads(f.read_text()) for f in files]
            for key,reference in oracle.items():
                if key not in runs[0]:
                    if name.endswith("_ternary") and reference["domain"]["period"]>2:continue
                    raise ValueError((name,key))
                nonempty=sum(bool(p["count"]) for p in reference["pins"])
                domain_hash=hashlib.sha256(json.dumps(reference["domain"],sort_keys=True).encode()).hexdigest()
                if domain_hash!=out[key]["domain_sha256"] or any(r[key]["nonempty"]!=nonempty for r in runs):
                    raise ValueError((key,"sequence oracle mismatch"))
                out[key].setdefault("distinct_sequence",{})[name]=dict(
                    files=[f.name for f in files],nonempty=nonempty,templates=len(reference["pins"]),
                    prefix_us={n:median(median(r[key]["samples_us"][n]) for r in runs)
                               for n in ("1","2","4","8","16","32","64","128")})
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--reference",type=Path,default=Path(__file__).with_name("results")/"orbit_cubes_oracle.json")
    p.add_argument("--builder",choices=("capture","capture-direct","capture-split","software","scan","ternary"),default="capture")
    p.add_argument("--library",type=Path)
    p.add_argument("--bitfile",type=Path,help="Use an explicit resident PL bitstream")
    p.add_argument("--reverse",action="store_true")
    p.add_argument("--repeats",type=int,default=5)
    p.add_argument("--summarize",type=Path)
    p.add_argument("--generate-sequence",action="store_true")
    p.add_argument("--sequence",type=Path)
    p.add_argument("--boundaries",action="store_true")
    a=p.parse_args()
    if a.repeats<1:p.error("positive repeat count required")
    if a.bitfile and (a.library or a.builder in ("ternary","scan")):p.error("--bitfile selects a resident PL compiler")
    if a.boundaries:data=boundaries(a.library,a.bitfile)
    elif a.generate_sequence:data=distinct_workloads(json.loads(a.reference.read_text()))
    elif a.sequence:data=compare_sequence(json.loads(a.sequence.read_text()),a.library,a.builder,a.repeats,a.bitfile)
    elif a.summarize:data=summarize(a.summarize)
    else:data=run(json.loads(a.reference.read_text()),a.library,a.builder,a.reverse,a.repeats,a.bitfile)
    a.output.write_text(json.dumps(data,indent=2)+"\n")


if __name__=="__main__":main()
