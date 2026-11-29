"""Return a verified first oscillator from a resident CPU or CUDA library."""
import argparse
from contextlib import contextmanager
import ctypes as C
import json
from pathlib import Path

from exact.query import expand_initial
from transfer.frontier import masks,rule_bytes


@contextmanager
def session(library,orbit=False):
    """Yield a callable returning phase-zero rows on success and None on exhaustion."""
    lib=C.CDLL(str(Path(library).resolve()))
    word,wide=C.c_uint32,C.c_uint64
    lib.frontier_open.argtypes=[C.c_char_p]
    lib.frontier_open.restype=C.c_void_p
    lib.frontier_free.argtypes=[C.c_void_p]
    lib.frontier_free.restype=None
    first=lib.orbit_first if orbit else lib.frontier_first
    first.argtypes=[C.c_void_p,word,word,word,word,wide,wide,word,C.POINTER(wide)]
    first.restype=C.c_int
    plans={}
    closed=False

    def run(q):
        if closed:raise RuntimeError("desktop search session is closed")
        if not isinstance(q,dict):raise ValueError("expected a query object")
        q=expand_initial(q)
        if set(q)-{"rule","width","height","period","statorless","on","off","limit"} or q.get("limit",1)!=1:
            raise ValueError("expected a single-witness query")
        w,h,p=q.get("width"),q.get("height"),q.get("period",1)
        s=q.get("statorless",False)
        maximum=4 if orbit else 8
        if (any(type(v)!=int for v in (w,h,p)) or not 1<=w<=maximum or not 1<=h<=maximum
                or not 1<=p<=4 or type(s)!=bool or (s and p==1)):
            raise ValueError("unsupported box, period or stator condition")
        rule=q.get("rule","B3/S23")
        if rule not in plans:
            table=rule_bytes(rule)
            if table[0]:raise ValueError("a vacuum exterior requires a non-B0 rule")
            handle=lib.frontier_open(table)
            if not handle:raise RuntimeError("desktop search initialization failed")
            plans[rule]=handle
        seed=wide()
        on,off=masks(q,w,h)
        outcome=first(plans[rule],w,h,p,s,on,off,50000000,C.byref(seed))
        if outcome==2:raise RuntimeError("search visit budget exhausted")
        if outcome not in (0,1):raise RuntimeError("desktop search failed ({})".format(outcome))
        return [(seed.value>>(8*y))&255 for y in range(h)] if outcome else None

    try:yield run
    finally:
        closed=True
        for handle in plans.values():lib.frontier_free(handle)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query",type=Path)
    parser.add_argument("--library",type=Path,required=True)
    parser.add_argument("--orbit",action="store_true")
    args=parser.parse_args()
    with session(args.library,args.orbit) as run:
        rows=run(json.loads(args.query.read_text()))
    print(json.dumps(dict(rows=rows,found=rows is not None)))


if __name__=="__main__":main()
