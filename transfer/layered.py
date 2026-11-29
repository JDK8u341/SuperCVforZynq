"""Compile finite-depth transfer expressions. No path counts are evaluated by the compiler."""
from array import array

from transfer.graph import append_rows,compile_graph

from pathlib import Path

PAD=1<<62
END_LAYER=1<<60

class FrontierCapacityError(ValueError):
    """A live numerical frontier cannot be addressed by one BRAM bank."""


def bitfile():
    output=Path(__file__).resolve().parent/"output"
    for name in ("layered_200.bit","layered_167.bit","layered_fast.bit"):
        preferred=output/name
        if preferred.is_file() and preferred.with_suffix(".hwh").is_file():return preferred
    return output/"layered.bit"


def fixed_rows(spec,width,height):
    """Build phase-zero row masks in the same (potentially transposed) box as the PL."""
    masks=[[0,0] for _ in range(max(width,height))]
    for index,key in enumerate(("on","off")):
        cells=spec.get(key,[])
        if not isinstance(cells,(list,tuple)):
            raise ValueError(key+" must contain [x,y] positions")
        for cell in cells:
            if not isinstance(cell,(tuple,list)) or len(cell)!=2 or any(type(c)!=int for c in cell):
                raise ValueError(key+" must contain [x,y] positions")
            x,y=cell
            if not (0<=x<width and 0<=y<height):
                raise ValueError(key+" position exceeds the search box")
            if width>height:x,y=y,x
            masks[y][index]|=1<<x
    if any(a&b for a,b in masks):raise ValueError("a cell cannot be both on and off")
    return tuple(map(tuple,masks)) if any(a or b for a,b in masks) else ()


def topology(rule,width,period,statorless,masks,tagged):
    g=compile_graph(rule,width,period,statorless,keep_paths=bool(masks),keep_tags=tagged)
    if not masks:
        return g["rows"],g["root"],g["reflection"],None,g.get("tags")
    adj=g["adjacency"]
    nr=len(g["phases"])
    ids={key:i for i,key in enumerate(adj)}
    # A fixed cell can distinguish two states that unconditional minimization
    # merged. Start from labeled pairs and defer all merging until each depth.
    edges=[[(ids[v],1) for v in out] for out in adj.values()]
    reflection=[(i,ids[(key%nr)*nr+key//nr]) for key,i in ids.items()]
    middle=[g["phases"][key%nr][0] for key in adj]
    return edges,ids[0],reflection,middle,g.get("tags")


def advance(rows,previous,table,middle,mask):
    new=[]
    on,off=mask
    for i,arcs in enumerate(rows):
        if (on or off) and (middle[i]&on!=on or middle[i]&off):
            new.append(-1)
            continue
        counts={}
        for col,weight in arcs:
            source=previous[col]
            if source>=0: counts[source]=counts.get(source,0)+weight
        expression=tuple(sorted(counts.items()))
        new.append(table.setdefault(expression,len(table)) if expression else -1)
    return new


def schedule(rule,width,height,period=1,statorless=False,masks=(),tagged=False):
    if width<1 or height<1 or width*height>64 or (masks and len(masks)!=height):
        raise ValueError("invalid layer-program dimensions")
    rows,root,reflection,middle,tags=topology(rule,width,period,statorless,masks,tagged)
    bottom=top=[0 if i==root else -1 for i in range(len(rows))]
    depth=(height+3)//2
    top_depth=(height+2)//2
    layers=[]
    for k in range(1,depth+1):
        table={}
        y=height+1-k
        lower_mask=masks[y] if masks and y<height else (0,0)
        upper_mask=masks[k-2] if masks and k>=2 else (0,0)
        same=bottom is top and lower_mask==upper_mask
        bottom=advance(rows,bottom,table,middle,lower_mask)
        if k<=top_depth:
            top=bottom if same else advance(rows,top,table,middle,upper_mask)
        layers.append(list(table))
    pairs=[(bottom[a],top[b]) for a,b in reflection if bottom[a]>=0 and top[b]>=0]
    # A forward-reachable class is only needed if some final product uses it.
    live=[set() for _ in layers]
    for a,b in pairs:
        live[-1].add(a)
        live[top_depth-1].add(b)
    for k in range(depth-1,0,-1):
        for dst in live[k]:
            live[k-1].update(c for c,_ in layers[k][dst])
    maps=[{old:new for new,old in enumerate(sorted(ids))} for ids in live]
    if any(len(m)>32768 for m in maps):
        raise FrontierCapacityError("layer exceeds 32768 on-chip counts")
    compact=[]
    for k,ids in enumerate(maps):
        previous=maps[k-1] if k else {0:0}
        compact.append([tuple((previous[c],w) for c,w in layers[k][dst]) for dst in ids])
    joined=[(maps[-1][a],maps[top_depth-1][b]) for a,b in pairs]
    if tagged:
        active_tags=(t for (a,b),t in zip(reflection,tags) if bottom[a]>=0 and top[b]>=0)
        joined=sorted(((a,b,t) for (a,b),t in zip(joined,active_tags)),key=lambda x:x[2])
    return compact,joined


def program(layers,pairs):
    code=array("Q")
    for rows in layers:
        start=len(code)
        for row in rows:
            if any(w>=2048 for _,w in row):
                row=[(c,min(w-offset,2047)) for c,w in row for offset in range(0,w,2047)]
            append_rows(code,[row])
        if len(code)==start: code.append(PAD)
        code.extend([PAD]*(-len(code)%16))
        code[-1]|=END_LAYER
    split=len(code)
    if pairs and len(pairs[0])==3:
        code.extend(a | (t>>10)<<15 | b<<32 | (t&1023)<<47 for a,b,t in pairs)
    else:
        code.extend(a | b<<32 for a,b in pairs)
    if not pairs: code.append(PAD)
    code.extend([PAD]*(-len(code)%16))
    return code,split
