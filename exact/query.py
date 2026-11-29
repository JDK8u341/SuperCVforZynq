"""Submit a bounded oscillator query to the native exact searcher."""
import argparse
import json
from pathlib import Path
import subprocess


def expand_initial(spec):
    if "initial" not in spec:return spec
    settings=dict(spec)
    rows=settings.pop("initial")
    if not isinstance(rows,list) or not rows or not all(isinstance(row,str) for row in rows):
        raise ValueError("initial must contain rows of '#', '.', '?'")
    width=settings.setdefault("width",len(rows[0]))
    height=settings.setdefault("height",len(rows))
    if len(rows)!=height or any(len(row)!=width or set(row)-set("#.?") for row in rows):
        raise ValueError("initial must be rectangular and match the specified dimensions")
    for ch,key in (("#","on"),(".","off")):
        cells=settings.get(key,[])
        if not isinstance(cells,(list,tuple)):raise ValueError(key+" must contain [x,y] positions")
        settings[key]=list(cells)+[(x,y) for y,row in enumerate(rows) for x,c in enumerate(row) if c==ch]
    return settings


def arguments(spec):
    flags = ("statorless", "tight", "connected", "symmetry_x", "any_period", "count_only")
    integers = ("width", "height", "period", "population", "min_pop", "max_pop", "limit", "max_nodes")
    if not isinstance(spec, dict):
        raise ValueError("exact query must be an object")
    unknown = spec.keys() - set(flags + integers + ("initial", "on", "off"))
    if unknown:
        raise ValueError("unknown exact feature: " + ", ".join(sorted(unknown)))
    argv = []
    for key in flags:
        if key in spec and type(spec[key]) is not bool:
            raise ValueError(key + " must be boolean")
        if spec.get(key):
            argv.append("--" + key.replace("_", "-"))
    settings = expand_initial(spec)
    if "width" not in settings or "height" not in settings:
        raise ValueError("specify width and height or provide initial rows")
    if "population" in settings and ("min_pop" in settings or "max_pop" in settings):
        raise ValueError("use either population or min_pop/max_pop")
    for key in integers:
        if key in settings:
            if type(settings[key]) is not int or settings[key] < 0:
                raise ValueError(key + " must be a nonnegative integer")
            argv += ["--" + key.replace("_", "-"), str(settings[key])]
    for key in ("on","off"):
        for cell in settings.get(key, []):
            if not isinstance(cell,(tuple,list)) or len(cell) != 2 or any(type(n) is not int or n<0 for n in cell):
                raise ValueError(key + " must contain [x,y] positions")
            argv += ["--"+key, "{},{}".format(*cell)]
    return argv


def search_exact(spec, binary=None, engine=None):
    """Yield each match from the native searcher followed by its summary."""
    if not isinstance(spec, dict):
        raise ValueError("exact query must be an object")
    rule = spec.get("rule", "B3/S23")
    if not isinstance(rule, str):
        raise ValueError("rule must be a B.../S... string")
    if engine in ("pl-layered","pl-factored","pl-frontier","pl-frontier8","pl-orbit4") or (engine is None and rule.upper()!="B3/S23"):
        spec=expand_initial(spec)
    if engine is None and binary is None and rule.upper()!="B3/S23" and spec.get("period") in (3,4):
        from transfer.frontier import BITFILE,FARM_BITFILE,ORBIT_BITFILE
        options=[("pl-frontier8",FARM_BITFILE),("pl-frontier",BITFILE)]
        if all(type(spec.get(k)) is int and 1<=spec[k]<=4 for k in ("width","height")):
            options.insert(0,("pl-orbit4",ORBIT_BITFILE))
        for name,path in options:
            if path.is_file() and path.with_suffix(".hwh").is_file() and (path.parent.parent/"libtransfer_mmio.so").is_file():
                engine=name
                break
    if engine in ("pl-frontier","pl-frontier8","pl-orbit4"):
        if binary is not None:raise ValueError("select the frontier overlay or a native executable")
        from transfer.frontier import BITFILE,FARM_BITFILE,ORBIT_BITFILE,search
        yield from search(spec,{"pl-frontier":BITFILE,"pl-frontier8":FARM_BITFILE,"pl-orbit4":ORBIT_BITFILE}[engine])
        return
    if (engine is None and binary is None and rule.upper()!="B3/S23" and
            spec.get("count_only") is True and spec.get("width")==spec.get("height") and
            not ("on" in spec or "off" in spec)):
        from transfer.signature_search import BITFILE
        from transfer.signatures import MODES
        if ((spec.get("width"),spec.get("period",1)) in MODES and BITFILE.is_file()
                and BITFILE.with_suffix(".hwh").is_file()
                and (BITFILE.parent.parent/"libtransfer_mmio.so").is_file()):
            engine="pl-signature"
    if engine=="pl-signature":
        if binary is not None: raise ValueError("select the signature overlay or a native executable")
        from transfer.signature_search import search
        yield from search(spec)
        return
    if engine in ("pl-layered","pl-transfer","pl-factored") or (engine is None and rule.upper()!="B3/S23"):
        if binary is not None: raise ValueError("select the transfer overlay or a native executable")
        from transfer.search import search
        use_layers=engine in ("pl-layered","pl-factored")
        use_factors=engine=="pl-factored"
        if engine is None:
            if "on" in spec or "off" in spec:
                use_layers=True
            else:
                from transfer.layered import bitfile
                from transfer.pack import DIRECTORY,identity
                w,h=spec.get("width"),spec.get("height")
                p=spec.get("period",1);s=spec.get("statorless",False)
                if (type(w)==int and type(h)==int and min(w,h)>0 and w*h<=64 and bitfile().is_file()
                        and bitfile().with_suffix(".hwh").is_file()):
                    w,h=sorted((w,h))
                    use_layers=all((DIRECTORY/identity(rule,w,ph,s,h)[1]).is_file()
                                   for ph in ([2,1] if p==2 and not s else [p]))
            if use_layers:
                from transfer.layered import fixed_rows
                from transfer.pack import cached_factor
                w,h=spec.get("width"),spec.get("height")
                if type(w)==int and type(h)==int and min(w,h)>0 and w*h<=64:
                    masks=fixed_rows(spec,w,h)
                    p,s=spec.get("period",1),spec.get("statorless",False)
                    use_factors=all(cached_factor(rule,min(w,h),max(w,h),ph,s,masks).is_file()
                                    for ph in ([2,1] if p==2 and not s else [p]))
        yield from search(spec,use_layers,use_factors)
        return
    if engine is not None:
        raise ValueError("unknown exact engine")
    if "rule" in spec: spec={k:v for k,v in spec.items() if k!="rule"}
    cmd = [str(binary or Path(__file__).with_name("life-exact")), *arguments(spec)]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as proc:
        try:
            for line in proc.stdout:
                yield json.loads(line)
            if proc.wait():
                raise subprocess.CalledProcessError(proc.returncode,cmd)
        finally:
            if proc.poll() is None:
                proc.terminate()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("query", type=Path)
    p.add_argument("--binary", type=Path)
    p.add_argument("--engine", choices=("pl-transfer","pl-signature","pl-layered","pl-factored","pl-frontier","pl-frontier8","pl-orbit4"))
    args = p.parse_args()
    try:
        for row in search_exact(json.loads(args.query.read_text()),args.binary,args.engine):
            print(json.dumps(row),flush=True)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        p.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    main()
