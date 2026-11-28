"""Factor independent local observations by their exact finite domains of influence."""
from itertools import product
import time


def decompose(parsed, limit, deadline, count_only, search, replay):
    fixed,free,checks,translations,horizon=parsed
    if translations or len(free)<7 or any(
            ("exact" in c or "min_pop" in c or "max_pop" in c)
            for group in checks.values() for c in group):
        return None
    atoms=[(t,pos,kind) for t,group in checks.items() for c in group
           for kind in ("live","dead") for pos in c.get(kind,())]
    if len(atoms)<2 or len(atoms)*(len(free)+len(fixed))>2_000_000:
        return None
    parent=list(range(len(free)))
    def root(i):
        while i!=parent[i]:
            parent[i]=parent[parent[i]]
            i=parent[i]
        return i
    dependencies=[]
    for t,(x,y),_ in atoms:
        group=[i for i,(u,v) in enumerate(free) if abs(x-u)<=t and abs(y-v)<=t]
        if group:
            head=root(group[0])
            for i in group[1:]:
                parent[root(i)]=head
        dependencies.append(group)
    owners={root(group[0]) for group in dependencies if group}
    if len(owners)<2:
        return None
    parts={}
    for (t,pos,kind), group in zip(atoms,dependencies):
        owner=root(group[0]) if group else -1
        part=parts.setdefault(owner,{"free":set(),"fixed":set(),"obs":{}})
        part["free"].update(free[i] for i in group)
        # Outside initial fixed cells cannot influence this observation either.
        part["fixed"].update((u,v) for u,v in fixed if abs(pos[0]-u)<=t and abs(pos[1]-v)<=t)
        obs=part["obs"].setdefault(t,{"time":t,"live":[],"dead":[]})
        obs[kind].append(pos)
    used=set().union(*(part["free"] for part in parts.values()))
    ignored=sorted(set(free)-used)
    result=dict(solutions=[],hits=0,exhaustive=True,stop="complete",horizon=horizon,
                free_cells=len(free),variables=0,clauses=0,engine="causal-factors",
                count_only=count_only,irrelevant_free=len(ignored),factors=len(owners),factor_solves=0)
    choices=[]
    equivalent={}
    total=1<<len(ignored)
    try:
        for part in sorted(parts.values(),key=lambda p:len(p["free"])):
            remaining=None if deadline is None else deadline-time.monotonic()
            if remaining is not None and remaining<=0:
                raise TimeoutError
            sub={"fixed":list(part["fixed"]),"free":list(part["free"]),
                 "checkpoints":list(part["obs"].values())}
            if count_only:
                # Translation-invariant Life gives identical assignment counts
                # for equal normalized component queries in this single search.
                anchor=min(sub["free"] or sub["fixed"] or [(0,0)])
                def normalized(points):
                    return tuple(sorted((x-anchor[0],y-anchor[1]) for x,y in points))
                key=(normalized(sub["fixed"]),normalized(sub["free"]),
                     tuple(sorted((c["time"],normalized(c["live"]),normalized(c["dead"]))
                                  for c in sub["checkpoints"])))
                if key in equivalent:
                    total*=equivalent[key]
                    continue
            piece=search(sub,limit=limit,timeout=remaining,count_only=count_only)
            result["factor_solves"]+=1
            if piece["stop"]=="timeout":
                raise TimeoutError
            if not piece["hits"]:
                return result
            total*=piece["hits"]
            if count_only:
                equivalent[key]=piece["hits"]
            else:
                choices.append([set(map(tuple,s["free_live"])) for s in piece["solutions"]])
        if count_only:
            result["hits"]=total
            return result
        for assignment in product(*choices):
            active=set().union(*assignment)
            for mask in range(1<<len(ignored)):
                opt=active | {p for j,p in enumerate(ignored) if mask>>j&1}
                seed=fixed | opt
                if not replay(seed,parsed,deadline):
                    raise RuntimeError("independent replay rejected factored witness")
                result["solutions"].append(dict(seed=sorted(seed,key=lambda p:(p[1],p[0])),
                                                free_live=sorted(opt),verified=True))
                result["hits"]+=1
                if limit and result["hits"]>=limit:
                    result.update(exhaustive=False,stop="limit")
                    return result
    except TimeoutError:
        result.update(exhaustive=False,stop="timeout")
    return result
