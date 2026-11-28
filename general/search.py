"""Recover arbitrary finite Life seeds from constraints on multiple generations."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from general.cnf import Formula, TRUE, FALSE
from general.causal import decompose
from general.native import native_search, Unsupported
from functools import partial
from life_search import evolve

OFFSETS = tuple((i,j) for i in (-1,0,1) for j in (-1,0,1) if i or j)


def fields(obj, allowed):
    if not isinstance(obj, dict) or set(obj)-set(allowed):
        raise ValueError("unknown fields or expected object in {!r}".format(obj))


def integer(n, minimum=None):
    if type(n) is not int or (minimum is not None and n < minimum):
        raise ValueError("invalid integer {!r}".format(n))
    return n


def coords(values):
    if not isinstance(values,(tuple,list)):
        raise ValueError("coordinates must be a list of [x,y] pairs")
    result = set()
    for p in values:
        if not isinstance(p,(tuple,list)) or len(p) != 2:
            raise ValueError("invalid coordinate {!r}".format(p))
        result.add((integer(p[0]),integer(p[1])))
    return result


def parse(spec):
    fields(spec,("fixed","free","checkpoints","translations"))
    fixed,free = (coords(spec.get(k,[])) for k in ("fixed","free"))
    if fixed & free:
        raise ValueError("fixed and free coordinates overlap")
    checks, translations = {}, []
    for obj in spec.get("checkpoints",[]):
        fields(obj,("time","live","dead","exact","min_pop","max_pop"))
        t = integer(obj.get("time"),0)
        check = {k:coords(obj[k]) for k in ("live","dead","exact") if k in obj}
        for k in ("min_pop","max_pop"):
            if k in obj: check[k]=integer(obj[k],0)
        checks.setdefault(t,[]).append(check)
    for obj in spec.get("translations",[]):
        fields(obj,("from","to","dx","dy"))
        translations.append((integer(obj.get("from"),0),integer(obj.get("to"),0),
                             integer(obj.get("dx",0)),integer(obj.get("dy",0))))
    horizon = max([0]+list(checks)+[t for a,b,_,_ in translations for t in (a,b)])
    return fixed,sorted(free),checks,translations,horizon


def apply_check(cnf, state, check):
    exact = check.get("exact")
    if exact is None:
        must, dead = check.get("live",set()), check.get("dead",set())
    else:
        must = exact | check.get("live",set())
        dead = (state.keys()-exact) | check.get("dead",set())
        if must-exact:
            cnf.impossible = True
    if must & dead:
        cnf.impossible = True
    for site in must:
        cnf.require(state.get(site,FALSE))
        state[site] = TRUE
    for site in dead:
        cnf.require(-state.pop(site,FALSE))
    if "min_pop" in check or "max_pop" in check:
        known = sum(v==TRUE for v in state.values())
        uncertain = [v for v in state.values() if v!=TRUE]
        lower,upper = check.get("min_pop",0)-known, check.get("max_pop",len(state))-known
        if upper<0 or lower>len(uncertain) or lower>upper:
            cnf.impossible = True
        elif lower>0 or upper<len(uncertain):
            bits = cnf.count(uncertain)
            cnf.require(cnf.at_least(bits,lower))
            cnf.require(-cnf.at_least(bits,upper+1))


def next_state(cnf, state):
    # A possible birth needs three neighbors. Omitting every site outside this
    # finite frontier is exact on the infinite plane, including at negative x/y.
    adjacent = {}
    for (x,y),v in state.items():
        for dx,dy in OFFSETS:
            adjacent.setdefault((x+dx,y+dy),[]).append(v)
    future = {}
    for i,(p,neighbors) in enumerate(adjacent.items()):
        if i & 255 == 0: cnf.check_time()
        v = cnf.cell(state.get(p,FALSE),neighbors)
        if v!=FALSE: future[p]=v
    return future


def encode(cnf, parsed):
    fixed,free,checks,translations,horizon = parsed
    state = {p:TRUE for p in fixed}
    state.update((p,i+2) for i,p in enumerate(free))
    saved = {}
    needed = {t for a,b,_,_ in translations for t in (a,b)}
    for t in range(horizon+1):
        cnf.check_time()
        for c in checks.get(t,()):
            apply_check(cnf,state,c)
        if t in needed: saved[t]=state
        if cnf.impossible: return
        if t<horizon: state=next_state(cnf,state)
    for a,b,dx,dy in translations:
        shifted = {(x+dx,y+dy):v for (x,y),v in saved[a].items()}
        target = saved[b]
        for site in shifted.keys() | target.keys():
            cnf.require(-cnf.xor(shifted.get(site,FALSE),target.get(site,FALSE)))


def replay(seed, parsed, deadline=None):
    """Direct sparse set evolution verifies every returned seed with no artificial boundary."""
    _,_,checks,translations,horizon = parsed
    needed = {t for a,b,_,_ in translations for t in (a,b)}
    saved = {}
    state = set(seed)
    for t in range(horizon+1):
        if deadline is not None and time.monotonic() >= deadline: raise TimeoutError
        for c in checks.get(t,()):
            if c.get("live",set())-state or c.get("dead",set()) & state: return False
            if "exact" in c and c["exact"]!=state: return False
            if not c.get("min_pop",0)<=len(state)<=c.get("max_pop",len(state)): return False
        if t in needed: saved[t]=state
        if t<horizon: state=evolve(state)
    return all({(x+dx,y+dy) for x,y in saved[a]}==saved[b] for a,b,dx,dy in translations)


def solver_path(explicit):
    if explicit is not None:
        path=shutil.which(str(explicit))
    else:
        private = Path(__file__).resolve().with_name("vendor") / "minisat"
        path = (str(private) if private.is_file() and private.with_name("minisat.bin").is_file()
                and os.access(private,os.X_OK) else shutil.which("minisat"))
    if not path:
        raise FileNotFoundError("MiniSat executable missing; specify --solver or install general/vendor/minisat")
    return path


def solve_once(cnf,result_path,solver,deadline):
    cnf.check_time()
    cnf.finish_dimacs()
    remaining=None if deadline is None else max(0,deadline-time.monotonic())
    try:
        p = subprocess.run([solver,"-verb=0",str(cnf.path),str(result_path)],
                           stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=remaining)
    except subprocess.TimeoutExpired:
        raise TimeoutError from None
    if p.returncode==20: return None
    if p.returncode!=10:
        raise RuntimeError("MiniSat exit {}: {}".format(p.returncode,p.stderr.decode(errors="replace")[:500]))
    with result_path.open() as model:
        if model.readline().strip()!="SAT":
            raise RuntimeError("MiniSat returned a malformed SAT model")
        # MiniSat writes variables in ascending order. Read just the seed prefix
        # so a large assignment does not allocate the entire model on the ARM.
        positives=set()
        partial=""
        while True:
            chunk=model.read(65536)
            words=(partial+chunk).split()
            partial=words.pop() if chunk and not chunk[-1].isspace() else ""
            for word in words:
                lit=int(word)
                if not lit or abs(lit)>cnf.n_inputs+1: return positives
                if lit>0: positives.add(lit)
            if not chunk: return positives


def search_general(spec, limit=1, timeout=None, solver=None, engine="auto", count_only=False, *, scanner=None):
    if type(limit) is not int or limit<0: raise ValueError("limit must be a nonnegative integer")
    if timeout is not None and (not isinstance(timeout,(int,float)) or not math.isfinite(timeout) or timeout<=0):
        raise ValueError("timeout must be positive and finite")
    start=time.monotonic()
    deadline=None if timeout is None else start+timeout
    parsed=parse(spec)
    fixed,free,_,_,horizon=parsed
    if engine not in ("auto","bitboard","sat") or type(count_only) is not bool:
        raise ValueError("engine must be auto, bitboard or sat and count_only must be boolean")
    if scanner is not None and (solver is not None or engine=="sat"):
        raise ValueError("CUDA scanner cannot be combined with MiniSat")
    if count_only:
        limit=0
    if engine=="auto" and solver is None:
        subsearch=search_general if scanner is None else partial(search_general, scanner=scanner)
        factored=decompose(parsed,limit,deadline,count_only,subsearch,replay)
        if factored is not None:
            factored["seconds"]=time.monotonic()-start
            return factored
    if engine=="bitboard" or (engine=="auto" and solver is None):
        try:
            answer=native_search(parsed,limit,deadline,count_only,replay,
                                 force=(engine=="bitboard" or scanner is not None),scanner=scanner)
            answer["seconds"]=time.monotonic()-start
            return answer
        except Unsupported as error:
            if engine=="bitboard" or scanner is not None:
                raise ValueError(str(error)) from error
    solutions=[]
    hits=0
    reason="complete"
    native=None
    with tempfile.TemporaryDirectory(prefix="life-sat-") as directory:
        path=Path(directory)
        cnf=Formula(path/"query.cnf",len(free),deadline)
        try:
            encode(cnf,parsed)
            cnf.project_small_query()
            while not cnf.impossible:
                cnf.check_time()
                if free:
                    if native is None: native=solver_path(solver)
                    model=solve_once(cnf,path/"model",native,deadline)
                    if model is None: break
                    chosen={p for i,p in enumerate(free,2) if i in model}
                else:
                    chosen=set()
                seed=fixed | chosen
                if not replay(seed,parsed,deadline):
                    raise RuntimeError("independent Life replay rejected MiniSat seed")
                # Coordinates can be arbitrarily far apart. A dense bounding-box
                # RLE is therefore optional; coordinates always carry the full seed.
                hits+=1
                if not count_only:
                    points=sorted(seed,key=lambda p:(p[1],p[0]))
                    solutions.append(dict(seed=points, free_live=sorted(chosen), verified=True))
                if not free: break
                if limit and hits>=limit:
                    reason="limit"; break
                cnf.clause(tuple(-i if p in chosen else i for i,p in enumerate(free,2)))
        except TimeoutError:
            reason="timeout"
        finally:
            cnf.file.close()
    return dict(solutions=solutions, hits=hits, exhaustive=reason=="complete", stop=reason,
                horizon=horizon, free_cells=len(free), variables=cnf.variables, clauses=cnf.clauses,
                seconds=time.monotonic()-start, engine="sat", count_only=count_only)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("query",type=Path)
    p.add_argument("--limit",type=int,default=1,help="0 enumerates through exhaustion")
    p.add_argument("--timeout",type=float,help="wall-clock seconds for encoding and all solver calls")
    p.add_argument("--solver",help="MiniSat CLI executable")
    p.add_argument("--engine",choices=("auto","bitboard","sat"),default="auto")
    p.add_argument("--count-only",action="store_true",help="count through exhaustion without storing witnesses")
    args=p.parse_args()
    print(json.dumps(search_general(json.loads(args.query.read_text()),args.limit,args.timeout,args.solver,
                                    args.engine,args.count_only),
                     indent=2))
