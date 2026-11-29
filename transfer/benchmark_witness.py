"""Compare complete witness sets from LLS, rlifesrc or the PYNQ exact entry point."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from transfer.benchmark import INT
from transfer.check import brute
from transfer.rules import truth


def lls_witnesses(executable, width, height,period):
    layer = "\n".join(",".join("cell{}_{}".format(y, x) for x in range(width))
                      for y in range(height))
    command = [sys.executable, str(executable.resolve()), "--background", "vacuum",
               "-r", INT, "-p", ">=1", "-M", "2", "-S", "picosat", "--csv", "-v", "1", "-n"]
    layers=[layer,layer]
    if period==2:
        layers.insert(1,layer.replace("cell","phase"))
        command.extend(["-c","0","1"])
    result = subprocess.run(command, input="\n\n".join(layers)+"\n", text=True,
                            capture_output=True, check=True, cwd=executable.resolve().parent)
    lines = iter(line.strip() for line in result.stdout.splitlines() if line.strip())
    for header in lines:
        if header == "Unsatisfiable":
            if next(lines, None) is not None:
                raise ValueError("unexpected extra solver output")
            return
        if header.lower() != ("Rule = "+INT).lower():
            raise ValueError("unexpected LLS output: " + header)
        seed = 0
        for y in range(-1, height+1):
            row = [word.strip() for word in next(lines).split(",")]
            if len(row) != width+2 or set(row)-{"0","1"}:
                raise ValueError("invalid padded CSV row")
            for x, word in enumerate(row, -1):
                if word == "1":
                    if not (0 <= x < width and 0 <= y < height):
                        raise ValueError("live cell outside bounds")
                    seed |= 1 << (y*width+x)
        yield seed
    raise ValueError("enumeration did not finish with UNSAT")


def rust_witnesses(exe,w,h,p):
    result=subprocess.run([str(exe.resolve()),"-a","-r",INT,str(w),str(h),str(p)],
                          text=True,capture_output=True,check=True)
    found=set()
    table=truth(INT)
    for chunk in result.stdout.strip().split("\n\n"):
        header,*lines=chunk.splitlines()
        if header!="x = {}, y = {}, rule = {}".format(w,h,INT):
            raise ValueError("unexpected rlifesrc header: "+header)
        body="".join(lines)
        if not re.fullmatch(r"(?:[0-9]*[ob.$])+!",body):
            raise ValueError("unrecognized RLE")
        pts=[]
        x=y=0
        for digits,ch in re.findall(r"([0-9]*)([ob.$])",body):
            n=int(digits or 1)
            if ch=="$":
                x=0;y+=n
            else:
                if ch=="o": pts.extend((x+i,y) for i in range(n))
                x+=n
        if not pts or any(x>=w or y>=h for x,y in pts):
            raise ValueError("empty or out-of-bounds rlifesrc witness")
        phases=[pts]
        if p==2:
            seed=set(pts)
            candidates={(x+dx,y+dy) for x,y in seed for dx in (-1,0,1) for dy in (-1,0,1)}
            phases.append([(x,y) for x,y in candidates if table[sum(
                ((x+dx,y+dy) in seed)<<(4+dx+3*dy) for dx in (-1,0,1) for dy in (-1,0,1))]])
        # Every labeled phase and isotropic isometry is legal if the entire orbit fits.
        for _ in range(4):
            for sign in (1,-1):
                union={(sign*x,y) for phase in phases for x,y in phase}
                for dy in range(-min(y for x,y in union),h-max(y for x,y in union)):
                    for dx in range(-min(x for x,y in union),w-max(x for x,y in union)):
                        for phase in phases:
                            found.add(sum(1<<((y+dy)*w+sign*x+dx) for x,y in phase))
            phases=[[(-y,x) for x,y in phase] for phase in phases]
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--lls", type=Path, help="Use stock LLS and its installed PicoSAT")
    group.add_argument("--rlifesrc",type=Path,help="Use the upstream Rust Life Search CLI")
    parser.add_argument("--width", type=int, default=3)
    parser.add_argument("--height", type=int, default=3)
    parser.add_argument("--period",type=int,choices=(1,2),default=1)
    args = parser.parse_args()
    w, h = args.width, args.height
    start = time.perf_counter()
    if args.lls:
        seeds = list(lls_witnesses(args.lls,w,h,args.period))
        backend = "LLS 6 + PicoSAT"
    elif args.rlifesrc:
        seeds=list(rust_witnesses(args.rlifesrc,w,h,args.period))
        backend="rlifesrc 0.6.1 + labeled placements"
    else:
        from exact.query import search_exact
        seeds = []
        total = None
        for item in search_exact(dict(rule=INT,width=w,height=h,period=args.period),engine="pl-transfer"):
            if item["type"] == "match":
                seeds.append(sum(row << (i*w) for i,row in enumerate(item["rows"])))
            else:
                total = item["solutions"]
        if len(seeds) != total:
            raise ValueError("board summary differs from witness count")
        backend = "PL count + ARM reconstruction and replay"
    duration = time.perf_counter()-start
    if len(set(seeds)) != len(seeds) or set(seeds) != brute(INT,w,h,args.period,False):
        raise ValueError("witness multiset differs from independent exhaustive evolution")
    packed = b"".join(i.to_bytes(8,"little") for i in sorted(seeds))
    rec = dict(engine=backend,rule=INT,width=w,height=h,period=args.period,solutions=len(seeds),wall_s=duration,
               sha256_sorted_le64=hashlib.sha256(packed).hexdigest())
    args.output.write_text(json.dumps(rec,indent=2)+"\n")
    print(rec)


if __name__=="__main__":
    main()
