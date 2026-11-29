"""Factor disconnected light cones and combine exact local periods and witnesses."""
from contextlib import contextmanager
from math import gcd

from transfer.orbit_pipe import BITFILE,session as pipe_session
from transfer.frontier import rule_words
from exact.query import expand_initial


def components(points,radius):
    # Spatial buckets keep isolated components linear in the size of the layout.
    side=radius+1
    buckets={}
    for x,y in points:buckets.setdefault((x//side,y//side),set()).add((x,y))
    while buckets:
        key=next(iter(buckets))
        stack=[buckets[key].pop()]
        if not buckets[key]:del buckets[key]
        group=[]
        while stack:
            x,y=stack.pop();group.append((x,y));bx,by=x//side,y//side
            for v in range(by-1,by+2):
                for u in range(bx-1,bx+2):
                    key=u,v
                    bucket=buckets.get(key)
                    if not bucket:continue
                    near={q for q in bucket if max(abs(q[0]-x),abs(q[1]-y))<=radius}
                    stack.extend(near);bucket.difference_update(near)
                    if not bucket:del buckets[key]
        yield group


@contextmanager
def session(*,bitfile=BITFILE,library=None,workers=1):
    with pipe_session(bitfile=bitfile,library=library,workers=workers) as compile_tile:
        def prepare(spec):
            if not isinstance(spec,dict):raise ValueError("expected a query object")
            q=expand_initial(spec)
            if set(q)-{"rule","width","height","period","statorless","on","off","displacement"}:
                raise ValueError("unknown orbit constraint")
            w,h=q.get("width"),q.get("height")
            p=q.get("period",1);s=q.get("statorless",False);d=q.get("displacement",[0,0])
            if (any(type(v)!=int for v in (w,h,p)) or min(w,h)<1 or not 1<=p<=6 or
                    type(s)!=bool or not isinstance(d,(list,tuple)) or len(d)!=2 or
                    any(type(v)!=int or abs(v)>1 for v in d) or (s and (p==1 or any(d)))):
                raise ValueError("invalid geometry, period, displacement or stator constraint")
            rule=q.get("rule","B3/S23");rule_words(rule)
            sets=[]
            for key in ("on","off"):
                group=set()
                for cell in q.get(key,[]):
                    if (not isinstance(cell,(list,tuple)) or len(cell)!=2 or any(type(v)!=int for v in cell)
                            or not 0<=cell[0]<w or not 0<=cell[1]<h):raise ValueError("invalid pin coordinate")
                    group.add(tuple(cell))
                sets.append(group)
            on,off=sets
            if on&off:raise ValueError("conflicting pins")
            points={(x,y) for y in range(h) for x in range(w) if (x,y) not in off}
            moving=any(d)
            periods=[p] if moving else [k for k in range(1,p+1) if p%k==0 and (k!=1 or not s)]
            tiles=[];compiled={}
            for group in components(points,2*p):
                xs,ys=zip(*group);mandatory=any(pt in on for pt in group)
                tile=[]
                for k in periods:
                    margin=max(k-1,int(moving))
                    x0,y0=max(0,min(xs)-margin),max(0,min(ys)-margin)
                    x1,y1=min(w,max(xs)+margin+1),min(h,max(ys)+margin+1)
                    tw,th=x1-x0,y1-y0
                    if max(tw,th)>8:raise ValueError("a connected light cone exceeds the 8x8 engine capacity")
                    live={(x-x0,y-y0) for x,y in group if (x,y) in on}
                    possible={(x-x0,y-y0) for x,y in group}
                    layout=tuple("".join("#" if (x,y) in live else "?" if (x,y) in possible else "."
                                         for x in range(tw)) for y in range(th))
                    key=k,layout
                    if key not in compiled:
                        compiled[key]=compile_tile(dict(rule=rule,initial=list(layout),period=k,
                                                        displacement=d,statorless=s))
                    tile.append((key,k,x0,y0,tw,th))
                tiles.append((mandatory,tile))
            # When every nonempty component has the same allowed period, a
            # multiplicity is a power in the count. Translate the least local
            # witness only once per layout. Disjoint support means that
            # multiplying by a bitset of origins produces no binary carries.
            repeated={}
            if len(periods)==1:
                for mandatory,tile in tiles:
                    key,k,x0,y0,tw,th=tile[0]
                    offset=w*y0+x0
                    tag=(key,mandatory,tw,th)
                    n,first,origins=repeated.get(tag,(0,offset,0))
                    repeated[tag]=(n+1,min(first,offset),origins|(1<<offset) if mandatory else 0)
            has_mandatory=any(m for m,_ in tiles)
            def output(count,minimum,results):
                return dict(count=count,minimum=minimum,width=w,height=h,components=len(tiles),
                            distinct_local_scans=len(compiled),local_candidates=sum(a["candidates"] for a in results.values()),
                            exhaustive=True)
            def run():
                results={key:task() for key,task in compiled.items()}
                if len(periods)==1:
                    count,required,optional=1,0,None
                    for (key,mandatory,tw,th),(n,first,origins) in repeated.items():
                        a=results[key]
                        count*=pow(a["count"]+(not mandatory),n)
                        if a["count"]:
                            mask=(1<<tw)-1
                            value=sum(((a["minimum"]>>(8*y))&mask)<<(w*y) for y in range(th))
                            if mandatory:required|=value*origins
                            else:
                                candidate=value<<first
                                if optional is None or candidate<optional:optional=candidate
                    count-=not has_mandatory
                    minimum=(required if has_mandatory else optional) if count else None
                    return output(count,minimum,results)
                # Keep the all-empty assignment separate even when its period
                # is one. Minimum seeds occupy disjoint sets of bit positions.
                states={(1,False):(1,0)}
                for mandatory,tile in tiles:
                    choices=[] if mandatory else [(1,False,1,0)]
                    for key,k,x0,y0,tw,th in tile:
                        a=results[key]
                        if not a["count"]:continue
                        mask=(1<<tw)-1
                        m=sum(((a["minimum"]>>(8*y))&mask)<<(w*(y+y0)+x0) for y in range(th))
                        choices.append((k,True,a["count"],m))
                    new={}
                    for (period,used),(n,m) in states.items():
                        for k,nonempty,count,minimum in choices:
                            tag=(period*k//gcd(period,k),used or nonempty)
                            candidate=m|minimum
                            total,best=new.get(tag,(0,candidate))
                            new[tag]=(total+n*count,min(best,candidate))
                    states=new
                count,minimum=states.get((p,True),(0,None))
                return output(count,minimum,results)
            return run
        yield prepare
