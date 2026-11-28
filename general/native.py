"""Compile bounded spatiotemporal queries into a row-bitboard search plan."""
import ctypes as C
from functools import lru_cache
from itertools import combinations
import math
from pathlib import Path
import sys
import time


class Unsupported(Exception):
    """Use the unbounded-coordinate SAT encoder for this input."""


def interval_count(n, lo, hi, deadline):
    """Sum binomial coefficients, favoring the shorter tails when possible."""
    if lo==0 and hi==n:
        return 1<<n
    def subtotal(a,b):
        if a>b: return 0
        term=math.comb(n,a)
        value=term
        for k in range(a,b):
            if deadline is not None and (k&127)==0 and time.monotonic()>=deadline:
                raise TimeoutError
            term=term*(n-k)//(k+1)
            value+=term
        return value
    if hi-lo+1 <= lo+n-hi:
        return subtotal(lo,hi)
    return (1<<n)-subtotal(0,lo-1)-subtotal(0,n-hi-1)


class Site(C.Structure):
    _fields_ = [("word", C.c_int), ("bit", C.c_uint32)]


class Check(C.Structure):
    _fields_ = [(k, C.c_int) for k in ("at", "lo", "hi", "exact", "begin", "live_end", "end")]


class Shift(C.Structure):
    _fields_ = [(k, C.c_int) for k in ("at", "source", "dx", "dy")]


class Plan(C.Structure):
    _fields_ = [(k, C.c_int) for k in ("words", "height", "horizon", "nfree", "nfixed",
                                        "nchecks", "nshifts", "nsnap", "top", "bottom", "left", "right")] + [
        ("free", C.POINTER(Site)), ("fixed", C.POINTER(Site)), ("masks", C.POINTER(Site)),
        ("checks", C.POINTER(Check)), ("shifts", C.POINTER(Shift)), ("save", C.POINTER(C.c_int))]


@lru_cache(maxsize=1)
def library():
    filename = "bitboard.dll" if sys.platform == "win32" else "libbitboard.so"
    try:
        scan = C.CDLL(str(Path(__file__).with_name(filename))).general_scan
    except OSError as exc:
        raise Unsupported("build the native library with general/build.sh or general/build_windows.cmd") from exc
    scan.argtypes = [C.POINTER(Plan), C.c_uint32, C.c_int, C.c_int, C.POINTER(C.c_uint32),
                     C.c_int, C.c_int, C.c_double, C.POINTER(C.c_int), C.POINTER(C.c_int),
                     C.POINTER(C.c_uint32)]
    scan.restype = C.c_int
    return scan


def native_search(parsed, limit, deadline, count_only, replay, force=False, capture=None, scanner=None):
    fixed, original_free, checks, translations, horizon = parsed
    result = dict(solutions=[], hits=0, exhaustive=True, stop="complete", horizon=horizon,
                  free_cells=len(original_free), variables=0, clauses=0, engine="bitboard",
                  count_only=count_only, tested_assignments=0, irrelevant_free=0)
    if deadline is not None and time.monotonic()>=deadline:
        result.update(exhaustive=False,stop="timeout")
        return result
    unknown = set(original_free)
    chosen, forbidden = set(), set()
    low, high = 0, len(fixed)+len(original_free)
    for check in checks.get(0, ()):
        required = check.get("live", set())
        excluded = check.get("dead", set())
        if "exact" in check:
            target=check["exact"]
            required = required | target
            excluded = excluded | ((unknown | fixed) - target)
        if required - (unknown | fixed) or fixed & excluded:
            return result
        chosen |= required & unknown
        forbidden |= excluded & unknown
        low = max(low, check.get("min_pop", low))
        high = min(high, check.get("max_pop", high))
    if chosen & forbidden:
        return result
    unknown -= chosen | forbidden
    base = fixed | chosen
    lo, hi = max(0, low-len(base)), min(len(unknown), high-len(base))
    if hi < lo:
        return result
    if horizon==0 and not translations:
        # Initial-only features reduce exactly to interval cardinality after
        # fixing the required live/dead bits, regardless of coordinate span.
        result["engine"]="cardinality"
        if count_only:
            try:
                result["hits"]=interval_count(len(unknown),lo,hi,deadline)
            except TimeoutError:
                result.update(exhaustive=False,stop="timeout")
            return result
        for k in range(lo,hi+1):
            for extras in combinations(sorted(unknown),k):
                opt=chosen | set(extras)
                seed=fixed | opt
                try:
                    if not replay(seed,parsed,deadline):
                        raise RuntimeError("independent replay rejected cardinality witness")
                except TimeoutError:
                    result.update(exhaustive=False,stop="timeout")
                    return result
                result["solutions"].append(dict(seed=sorted(seed,key=lambda p:(p[1],p[0])),
                                                free_live=sorted(opt),verified=True))
                result["hits"]+=1
                if original_free and limit and result["hits"]>=limit:
                    result.update(exhaustive=False,stop="limit")
                    return result
        return result
    # The past light cone of each local observation contains all its possible
    # causes, even if intermediate cells interact with a distant fixed pattern.
    global_condition = translations or any(
        t and ("exact" in c or "min_pop" in c or "max_pop" in c)
        for t, group in checks.items() for c in group)
    ignored = []
    seed_fixed = base
    if not global_condition and lo == 0 and hi == len(unknown):
        observed = [(x,y,t) for t, group in checks.items() if t
                    for c in group for x,y in c.get("live", set()) | c.get("dead", set())]
        def influential(site):
            return any(abs(site[0]-x)<=t and abs(site[1]-y)<=t for x,y,t in observed)
        ignored = sorted(p for p in unknown if not influential(p))
        unknown.difference_update(ignored)
        seed_fixed = {p for p in base if influential(p)}
        hi = len(unknown)
    free = sorted(unknown)
    result["irrelevant_free"] = len(ignored)
    if len(free)>30 or horizon>2048:
        raise Unsupported("native range exceeded")
    sites = seed_fixed | unknown
    xmin = min((x for x,y in sites),default=0)
    xmax = max((x for x,y in sites),default=0)
    ymin = min((y for x,y in sites),default=0)
    ymax = max((y for x,y in sites),default=0)
    xorigin, yorigin = xmin-horizon, ymin-horizon-1
    width = xmax-xmin+1+2*horizon
    height = ymax-ymin+1+2*horizon+2
    words = (width+31)//32
    saved = sorted({min(a,b) for a,b,_,_ in translations})
    if height*words*(3+len(saved)) > 1_500_000:
        raise Unsupported("dispersed coordinates or temporal snapshots exceed native memory budget")
    trials = sum(math.comb(len(free), k) for k in range(lo,hi+1))
    if not force and trials*words*height*(horizon+1)>800_000_000:
        raise Unsupported("SAT selected for the estimated exhaustive search size")
    def site(pos):
        x,y = pos[0]-xorigin, pos[1]-yorigin
        return Site(y*words+x//32, 1 << (x % 32))
    def within(pos):
        return 0 <= pos[0]-xorigin < width and 1 <= pos[1]-yorigin < height-1
    masks, tests = [], []
    max_pop = words*height*32
    for t, group in sorted(checks.items()):
        if t == 0:
            continue
        for c in group:
            exact = c.get("exact")
            live = c.get("live", set()) | (exact or set())
            dead = c.get("dead", set())
            if (live & dead or any(not within(p) for p in live)
                    or (exact is not None and live != exact)):
                return result
            minimum, maximum = c.get("min_pop", 0), min(max_pop,c.get("max_pop",max_pop))
            if minimum>maximum:
                return result
            start = len(masks)
            masks.extend(site(p) for p in sorted(live))
            live_end = len(masks)
            masks.extend(site(p) for p in sorted(dead) if within(p))
            tests.append(Check(t,minimum,maximum,-1 if exact is None else len(exact),
                               start,live_end,len(masks)))
    shifts, snapshots = [], {t:i for i,t in enumerate(saved)}
    for a,b,dx,dy in translations:
        if b<a:
            a,b,dx,dy = b,a,-dx,-dy
        # Beyond this distance the source and destination never overlap.
        dx=max(-words*32,min(words*32,dx))
        dy=max(-height,min(height,dy))
        shifts.append(Shift(b,snapshots[a],dx,dy))
    shifts.sort(key=lambda s:s.at)
    def array(kind, items):
        return (kind*len(items))(*items)
    plan=Plan(words,height,horizon,len(free),len(seed_fixed),len(tests),len(shifts),len(saved),
              ymin-yorigin,ymax-yorigin,xmin-xorigin,xmax-xorigin,
              array(Site,[site(p) for p in free]),array(Site,[site(p) for p in sorted(seed_fixed)]),
              array(Site,masks),array(Check,tests),array(Shift,shifts),
              array(C.c_int,[snapshots.get(t,-1) for t in range(horizon+1)]))
    if lo==0 and hi==len(free):
        ranges=[(-1,0,1<<len(free))]
    else:
        ranges=[(k,(1<<k)-1,math.comb(len(free),k)) for k in range(lo,hi+1)]
    if capture is not None:
        return capture(plan,ranges,len(ignored))
    scan = library() if scanner is None else scanner
    if scanner is not None:
        scanner.validate(plan)
    capacity=0 if count_only else 1024
    batch_size = (262144 if scanner is None else 4096) if count_only else capacity
    output=(C.c_uint32*capacity)()
    multiplier=1<<len(ignored)
    try:
        for weight, first, remaining in ranges:
            while remaining:
                budget = 0 if deadline is None else deadline-time.monotonic()
                if deadline is not None and budget<=0:
                    raise TimeoutError
                done,hits,following=C.c_int(),C.c_int(),C.c_uint32()
                chunk=min(remaining,batch_size)
                stop=0 if count_only or not limit or scanner is not None else min(
                    chunk,(limit-result["hits"]+multiplier-1)//multiplier)
                status=scan(C.byref(plan),first,weight,chunk,output,capacity,stop,
                            budget if scanner is None else 0,
                            C.byref(done),C.byref(hits),C.byref(following))
                if status<0:
                    if scanner is not None:
                        raise RuntimeError("CUDA Life scan failed")
                    raise MemoryError("native search workspace allocation failed")
                if deadline is not None and time.monotonic()>=deadline and scanner is not None:
                    raise TimeoutError
                result["tested_assignments"]+=done.value
                if count_only:
                    result["hits"]+=hits.value*multiplier
                else:
                    for idx in range(hits.value):
                        bits=output[idx]
                        active = chosen | {p for j,p in enumerate(free) if bits>>j&1}
                        for assignment in range(multiplier):
                            opt = active | {p for j,p in enumerate(ignored) if assignment>>j&1}
                            seed = fixed | opt
                            if not replay(seed,parsed,deadline):
                                raise RuntimeError("independent Life replay rejected native seed")
                            result["solutions"].append(dict(seed=sorted(seed,key=lambda p:(p[1],p[0])),
                                                            free_live=sorted(opt),verified=True))
                            result["hits"]+=1
                            if limit and result["hits"]>=limit and original_free:
                                result.update(exhaustive=False,stop="limit")
                                return result
                if status==1:
                    raise TimeoutError
                remaining-=done.value
                first=following.value
    except TimeoutError:
        result.update(exhaustive=False, stop="timeout")
    return result
