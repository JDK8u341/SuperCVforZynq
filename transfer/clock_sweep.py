"""Measure identical placed-and-routed logic at its qualified clock and lower FCLK0 rates."""
import argparse
from array import array
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from statistics import median
import time
import xml.etree.ElementTree as ET

from transfer.benchmark import INT
from transfer.search import session


def check_build(path):
    hwh=ET.parse(path.with_suffix(".hwh"))
    params={p.get("NAME"):p.get("VALUE") for p in hwh.iter("PARAMETER")}
    div=int(params["PCW_FCLK0_PERIPHERAL_DIVISOR0"])*int(params["PCW_FCLK0_PERIPHERAL_DIVISOR1"])
    text=path.with_name(path.stem+"_timing.rpt").read_text()
    lines=text.splitlines()
    line=next(i for i,s in enumerate(lines) if "WNS(ns)" in s and "WHS(ns)" in s)
    fields=lines[line+2].split()
    setup,hold,pulse=map(float,(fields[0],fields[4],fields[8]))
    if min(setup,hold,pulse)<0: raise ValueError("bitstream timing failed")
    return div,dict(setup_ns=float(setup),hold_ns=float(hold),
                    bit_sha256=hashlib.sha256(path.read_bytes()).hexdigest())


@contextmanager
def workload(path):
    if path.stem in ("orbit_resident","orbit_resident_mmcm"):
        from transfer.orbit_cubes import compiler_session
        cases=json.loads(Path(__file__).with_name("results").joinpath("orbit_cubes_oracle.json").read_text())
        with compiler_session(bitfile=path) as build:
            queries=[]
            for key,method in (("int_statorless20","capture-split"),
                               ("int_statorless20","capture-direct"),
                               ("known_orthogonal_c6","capture-direct")):
                domain=cases[key]["domain"]
                ref=cases[key]["pins"][0]
                def run(domain=domain,method=method,ref=ref):
                    index=build(domain,builder=method)
                    answer=index.query({})
                    if any(answer[k]!=ref[k] for k in ("count","minimum","candidates")) or not answer["exhaustive"]:
                        raise RuntimeError(("resident census mismatch",answer,ref))
                    return answer["count"],index.stats["build_cycles"]
                queries.append((key+"_"+method,run,ref["count"]))
            yield queries
    elif path.stem in ("witness_index","witness_filter","witness_dma"):
        import numpy as np
        from transfer.witness_index import session as index_session
        from transfer.benchmark_index import make_inputs,expected
        # Use the same on/off masks at every clock; every individual answer is
        # compared, including zero. Prepare reference seeds outside the timing.
        from transfer.check import brute
        seeds=np.asarray(sorted(sum(((s>>(3*y))&7)<<(4*y) for y in range(3))
                                for s in brute(INT,3,3,2,True)),dtype=np.uint16)
        with index_session(INT,3,3,2,True,bitfile=path) as submit:
            pins=make_inputs(np.random.RandomState(20261129),0x777,128)
            want=expected(pins,seeds)
            with_cycles=[]
            for n in (1,128):
                sample=pins[:n];ref=want[:n]
                def run(sample=sample,ref=ref):
                    got=submit(sample)
                    if not np.array_equal(got,ref):raise RuntimeError("indexed witness mismatch")
                    return int(got.sum()),submit.read_cycles()
                with_cycles.append(("templates_"+str(n),run,int(ref.sum())))
            yield with_cycles
    elif path.stem.startswith(("frontier","orbit4")):
        from transfer.frontier import session as frontier_session
        with frontier_session(path) as run:
            queries=[]
            for name,rule,p,s,expected in (("int_statorless",INT,2,True,1),
                                           ("life_p3","B3/S23",3,False,0),
                                           ("p4_nostator","B345/S25",4,True,1)):
                search=run.prepare_first(dict(rule=rule,width=3,height=3,period=p,statorless=s))
                def first(search=search):
                    seed,cycles=search()
                    return int(seed is not None),cycles
                queries.append((name,first,expected))
            yield queries
    elif path.stem=="signature":
        from transfer.signature_search import session as signature_session,encode
        with signature_session(path) as prepare:
            queries=[]
            for name,w,p,s,count in (("int_still4",4,1,False,333),("int_statorless3",3,2,True,8)):
                run=prepare(array("I",encode(INT,w,w,p,s)))
                def single(run=run):
                    values,cycles=run()
                    return values[0],cycles[0]
                queries.append((name,single,count))
            yield queries
    else:
        with session(path) as s:
            yield [("int_still8",s.prepare(INT,8,8),225249715007),
                   ("life_still8",s.prepare("B3/S23",8,8),4782724),
                   ("life_p2",s.prepare("B3/S23",5,10,2),39580),
                   ("int_statorless",s.prepare(INT,4,4,2,True),22)]


def main():
    from pynq import MMIO
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("bitfile",type=Path)
    ap.add_argument("output",type=Path)
    ap.add_argument("--samples",type=int,default=31)
    args=ap.parse_args()
    if args.samples<1:ap.error("sample count must be positive")
    fastest,report=check_build(args.bitfile)
    report["sweeps"]=[]
    slow=max(12,fastest+2) if args.bitfile.stem.startswith(("frontier","orbit4","witness_")) else 10
    divisors=list(range(slow,fastest-1,-1))
    with workload(args.bitfile) as queries:
        ctrl=MMIO(0xf8000000,4096)
        device=MMIO(0x43c00000,4096)
        orig=ctrl.read(0x170)
        if (orig>>4)&3 or (ctrl.read(0x108)>>12)&127!=30:
            raise ValueError("expected the board's 1000 MHz IO PLL as FCLK source")
        if ((orig>>8)&63)*((orig>>20)&63)!=fastest:
            raise ValueError("PS dividers disagree with timing-qualified build")
        from life_search import board_clock_mhz
        ratio=1.0
        if args.bitfile.stem=="orbit_resident_mmcm":
            tree=ET.parse(args.bitfile.with_suffix(".hwh"))
            wizard=next(m for m in tree.iter("MODULE") if m.get("INSTANCE")=="search_clock")
            cfg={p.get("NAME"):p.get("VALUE") for p in wizard.iter("PARAMETER")}
            ratio=float(cfg["MMCM_CLKFBOUT_MULT_F"])/(int(cfg["MMCM_DIVCLK_DIVIDE"])*float(cfg["MMCM_CLKOUT0_DIVIDE_F"]))
            # The clock wizard IP is characterized with its specified input
            # frequency. Keep the MMCM input, VCO and feedback loop fixed.
            divisors=[fastest]
        report.update(original_fclk_register=hex(orig),fclk_mhz=board_clock_mhz(),search_clock_ratio=ratio)
        try:
            for div in divisors+list(reversed(divisors)):
                if device.read(4)&1: raise RuntimeError("search core is busy")
                # One read-modify-write preserves source and enable and updates both
                # dividers together; there is no transient intermediate divider.
                word=(orig&~((63<<8)|(63<<20))) | div<<8 | 1<<20
                ctrl.write(0x170,word)
                time.sleep(0.005)
                if ctrl.read(0x170)!=word:raise RuntimeError("FCLK divider write failed")
                rec=dict(divisor=div,nominal_mhz=1000/div*ratio,search_mhz=board_clock_mhz()*ratio,
                         register=hex(word),queries={})
                for name,run,expected in queries:
                    observed=run()[0]
                    if observed!=expected:raise RuntimeError((div,name,observed,expected))
                    wall=[];cycles=[]
                    for _ in range(args.samples):
                        start=time.perf_counter()
                        count,ticks=run()
                        wall.append(time.perf_counter()-start)
                        cycles.append(ticks)
                        if count!=expected: raise RuntimeError("count changed at selected clock")
                    rec["queries"][name]=dict(count=expected,seconds=wall,cycles=cycles,
                                              median_s=median(wall),median_cycles=median(cycles))
                report["sweeps"].append(rec)
                args.output.write_text(json.dumps(report,indent=2)+"\n")
                print(div,rec["queries"][queries[0][0]]["median_s"],flush=True)
        finally:
            ctrl.write(0x170,orig)
            if ctrl.read(0x170)!=orig:raise RuntimeError("failed to restore qualified clock")


if __name__=="__main__":
    main()
