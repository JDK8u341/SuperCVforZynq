"""Cross-check rule-independent signatures with graph counts and optionally cycle RTL."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from transfer.benchmark import INT
from transfer.graph import compile_graph,walks
from transfer.signatures import MODES,flip_mask,generate,signatures
from transfer.rules import classes


def verify_report(path):
    from transfer.benchmark_signature import cases
    records=json.loads(path.read_text())["cases"]
    labels=sorted(set(classes().values()))
    for name,words in cases():
        expected=[]
        for i in range(0,len(words),5):
            mask=sum(v<<(32*k) for k,v in enumerate(words[i:i+4]))
            bits=mask ^ (((1<<51)-1)<<51)
            parts=[]
            for center in (0,1):
                part="BS"[center]
                for count in range(9):
                    letters=[letter for j,(n,letter) in enumerate(labels) if n==count and bits>>(j+51*center)&1]
                    if letters: part+=str(count)+"".join(letters)
                parts.append(part)
            rule="/".join(parts)
            assert flip_mask(rule)==mask
            mode=words[i+4]
            n,p=MODES[mode&3]; s=bool(mode&4)
            total=walks(compile_graph(rule,n,p,s),n)
            total-=walks(compile_graph(rule,n),n) if p==2 and not s else 1
            expected.append(total)
        if expected!=records[name]["counts"]: raise ValueError("row-transfer mismatch in "+name)
    print("All 260 measured rule descriptors agree with independent row transfers.")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--iverilog")
    ap.add_argument("--vvp")
    ap.add_argument("--report",type=Path,help="Verify every measured compiled rule against row transfers")
    args=ap.parse_args()
    if args.report: verify_report(args.report)
    checks=[]
    for mode,(n,p) in enumerate(MODES):
        entries=signatures(n,p)
        for rule in (INT,"B3/S23","B/S012345678","B/S","B1c2-a/S3n","B2cek3-n/S02ik4-r"):
            flips=flip_mask(rule)
            for s in ([False,True] if p==2 else [False]):
                expected=walks(compile_graph(rule,n,p,s),n)
                expected-=walks(compile_graph(rule,n),n) if p==2 and not s else 1
                actual=sum(u if s else w for a,b,w,u in entries if not (a&flips or b&~flips))
                assert actual==expected,(rule,n,p,s,actual,expected)
                checks.append(f"{flips:x} {mode} {int(s)} {expected}\n")
    print(len(checks),"symbolic counts agree with independent row transfers")
    if not args.iverilog: return
    rtl=Path(__file__).parent
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        generate(tmp)
        queries=tmp/"queries.txt"
        queries.write_text("".join(checks))
        sim=tmp/"sim"
        subprocess.run([args.iverilog,"-g2012","-I",str(tmp),"-s","signature_tb","-o",str(sim),
                        str(tmp/"signature_rom.v"),str(rtl/"signature_core.v"),str(rtl/"signature_tb.sv")],check=True)
        subprocess.run([args.vvp,str(sim),"+queries="+queries.as_posix()],check=True)


if __name__=="__main__":
    main()
