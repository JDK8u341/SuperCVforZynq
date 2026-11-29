"""Stage a routed FCLK0 image at a divider qualified by qualify_clock.tcl."""
import argparse
import csv
from decimal import Decimal
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET


def write_hwh(source,divisor,target):
    tree=ET.parse(source)
    params={p.get("NAME"):p.get("VALUE") for p in tree.iter("PARAMETER")}
    if params["PCW_FCLK0_PERIPHERAL_CLKSRC"]!="IO PLL" or int(params["PCW_IOPLL_CTRL_FBDIV"])!=30:
        raise ValueError("unsupported reference clock")
    d1=max(v for v in range(1,int(divisor**0.5)+1) if divisor%v==0)
    d0=divisor//d1
    if max(d0,d1)>63:raise ValueError("unrepresentable clock divisor")
    hz=round(999999990/divisor)
    old_hz=params["PCW_CLK0_FREQ"]
    old_freqs={old_hz,str(round(1e9/(int(params["PCW_FCLK0_PERIPHERAL_DIVISOR0"])*int(params["PCW_FCLK0_PERIPHERAL_DIVISOR1"]))))}
    attrs=dict(PCW_FCLK0_PERIPHERAL_DIVISOR0=str(d0),PCW_FCLK0_PERIPHERAL_DIVISOR1=str(d1),
        PCW_ACT_FPGA0_PERIPHERAL_FREQMHZ=f"{hz/1e6:.6f}",PCW_FPGA0_PERIPHERAL_FREQMHZ=f"{1000/divisor:.6f}",
        PCW_CLK0_FREQ=str(hz))
    for item in tree.iter():
        if item.tag=="PORT" and item.get("CLKFREQUENCY") in old_freqs:item.set("CLKFREQUENCY",str(hz))
        if item.tag=="PARAMETER":
            name=item.get("NAME")
            if name in attrs:item.set("VALUE",attrs[name])
            elif name=="FREQ_HZ" and item.get("VALUE") in old_freqs:item.set("VALUE",str(hz))
    tree.write(target,encoding="utf-8",xml_declaration=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("project",type=Path,help="Vivado life.xpr directory")
    p.add_argument("name",choices=("layered","signature","seam","frontier","frontier8","orbit4","witness_index","witness_filter","witness_dma","orbit_pipe","orbit_split","orbit_ternary","orbit_ternary4","orbit_cubes","orbit_cubes_dma","orbit_resident","orbit_resident_mmcm"))
    p.add_argument("timing",type=Path)
    p.add_argument("divisor",type=Decimal)
    p.add_argument("out",type=Path)
    p.add_argument("--rerouted",action="store_true",help="Use outputs of reroute_layered.tcl")
    args=p.parse_args()
    if args.name=="orbit_resident_mmcm":
        project,before,after=(args.timing/"mmcm.txt").read_text().splitlines()
        if Path(project).resolve()!=args.project.resolve() or Decimal(after)!=args.divisor:
            raise ValueError("MMCM checkpoint or output divider mismatch")
        tree=ET.parse(args.project/"life.gen/sources_1/bd/system/hw_handoff/system.hwh")
        wizard=next(m for m in tree.iter("MODULE") if m.get("INSTANCE")=="search_clock")
        params={p.get("NAME"):p.get("VALUE") for p in wizard.iter("PARAMETER")}
        if Decimal(params["MMCM_CLKOUT0_DIVIDE_F"])!=Decimal(before):
            raise ValueError("MMCM input metadata mismatch")
        old=Decimal(params["C_CLKOUT0_ACTUAL_FREQ"])
        new=old*Decimal(before)/args.divisor
        old_hz=str(round(old*1000000))
        new_hz=str(round(new*1000000))
        for p in wizard.iter("PARAMETER"):
            key=p.get("NAME")
            if key in ("MMCM_CLKOUT0_DIVIDE_F","C_MMCM_CLKOUT0_DIVIDE_F"):p.set("VALUE",after)
            elif key in ("C_CLKOUT0_ACTUAL_FREQ","C_CLKOUT1_OUT_FREQ","CLKOUT1_REQUESTED_OUT_FREQ","C_CLKOUT1_REQUESTED_OUT_FREQ"):
                p.set("VALUE",format(new,".8f"))
        for node in tree.iter():
            if node.get("CLKFREQUENCY")==old_hz:node.set("CLKFREQUENCY",new_hz)
            if node.get("NAME")=="FREQ_HZ" and node.get("VALUE")==old_hz:node.set("VALUE",new_hz)
        args.out.mkdir(parents=True,exist_ok=True)
        tree.write(args.out/(args.name+".hwh"),encoding="utf-8",xml_declaration=True)
        for suffix in (".bit","_timing.rpt","_utilization.rpt"):
            shutil.copyfile(args.timing/(args.name+suffix),args.out/(args.name+suffix))
        return
    if args.divisor!=int(args.divisor):p.error("FCLK divider must be an integer")
    args.divisor=int(args.divisor)
    if args.rerouted:
        project,div=(args.timing/"clock.txt").read_text().splitlines()
        if args.name not in ("layered","frontier","frontier8","witness_dma","orbit_pipe","orbit_split","orbit_ternary","orbit_ternary4","orbit_cubes","orbit_cubes_dma","orbit_resident") or Path(project).resolve()!=args.project.resolve() or int(div)!=args.divisor:
            raise ValueError("rerouted checkpoint, project or divider mismatch")
        args.out.mkdir(parents=True,exist_ok=True)
        name=args.name if args.name in ("witness_dma","orbit_pipe","orbit_split","orbit_ternary","orbit_ternary4","orbit_cubes","orbit_cubes_dma","orbit_resident") else args.name+"_"+str(round(1000/args.divisor))
        write_hwh(args.project/"life.gen/sources_1/bd/system/hw_handoff/system.hwh",args.divisor,args.out/(name+".hwh"))
        for suffix in (".bit","_timing.rpt","_utilization.rpt"):
            shutil.copyfile(args.timing/(args.name+suffix),args.out/(name+suffix))
        return
    checkpoint=(args.project/"life.runs/impl_1/system_wrapper_routed.dcp").resolve()
    rows=list(csv.DictReader((args.timing/"clocks.tsv").read_text().splitlines(),delimiter="\t"))
    row=next((r for r in rows if int(r["divisor"])==args.divisor),None)
    if row is None or float(row["period_ns"])!=args.divisor or min(float(row[k]) for k in ("setup_ns","hold_ns"))<0:
        raise ValueError("divider did not pass setup and hold")
    recorded=(args.timing/"checkpoint.txt").read_text().strip()
    if Path(recorded).resolve()!=checkpoint:raise ValueError("timing results belong to another checkpoint")
    args.out.mkdir(parents=True,exist_ok=True)
    write_hwh(args.project/"life.gen/sources_1/bd/system/hw_handoff/system.hwh",args.divisor,args.out/(args.name+".hwh"))
    shutil.copyfile(checkpoint.with_name("system_wrapper.bit"),args.out/(args.name+".bit"))
    shutil.copyfile(args.timing/("div{}_timing.rpt".format(args.divisor)),args.out/(args.name+"_timing.rpt"))
    if (args.timing/"utilization.rpt").is_file():
        shutil.copyfile(args.timing/"utilization.rpt",args.out/(args.name+"_utilization.rpt"))


if __name__=="__main__":main()
