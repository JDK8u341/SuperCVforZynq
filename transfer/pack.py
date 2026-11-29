"""Portable row programs keyed by neighborhood truth table, width and phase constraints."""
import argparse
from array import array
import hashlib
import os
from pathlib import Path
import struct
import sys
import tempfile

from transfer.graph import compile_graph,program
from transfer import layered
from transfer.rules import truth

DIRECTORY=Path(__file__).resolve().parent/"programs"
# Magic identifies the word encoding and graph-compiler ABI. Height is a register.
HEADER=struct.Struct("<8sBBBBII32s32s")
MAGIC=b"SCVROW01"
LAYER_MAGIC=b"SCVLAY01"
SEAM_MAGIC=b"SCVSEA01"
FACTOR_MAGIC=b"SCVFAC01"
MAX_WORDS=1<<22


def identity(rule,width,period,statorless,height=0,seam=False):
    if type(width)!=int or width<1 or width>64 or type(period)!=int or period not in (1,2):
        raise ValueError("invalid row program dimensions")
    if type(statorless)!=bool or (statorless and period!=2):
        raise ValueError("invalid statorless flag")
    table=truth(rule)
    if table[0]:
        raise ValueError("B0 requires a changing exterior")
    digest=hashlib.sha256(table).digest()
    filename="{}-w{}-p{}-s{}.row".format(digest.hex(),width,period,int(statorless))
    if height:
        if type(height)!=int or height<1 or width*height>64:raise ValueError("invalid layer height")
        filename=filename[:-4]+"-h{}.{}".format(height,"seam" if seam else "layers")
    elif seam:raise ValueError("a seam program requires a height")
    return digest,filename


def layer_identity(rule,width,period,statorless,height,seam,factored,masks):
    digest,name=identity(rule,width,period,statorless,height,seam)
    if factored:
        if not height or seam:raise ValueError("factoring needs an untagged layer program")
        name=str(Path(name).with_suffix(".factor"))
    if masks:
        if (not height or seam or len(masks)!=height or any(
                type(a)!=int or type(b)!=int or min(a,b)<0 or (a|b)>=1<<width or a&b for a,b in masks)):
            raise ValueError("invalid phase-zero row masks for a layer program")
        raw=b"".join(struct.pack("<QQ",a,b) for a,b in masks)
        digest=hashlib.sha256(digest+raw).digest()
        name=digest.hex()+name[64:]
    return digest,name


def cached_factor(rule,width,height,period,statorless,masks=()):
    name=layer_identity(rule,width,period,statorless,height,False,True,masks)[1]
    return DIRECTORY/name


def write_factored_tree(rule,width,height,period,statorless,masks=(),directory=DIRECTORY):
    from transfer.factor import bisect_masks
    try:
        return [write_program(rule,width,period,statorless,directory,height,factored=True,masks=masks)]
    except layered.FrontierCapacityError:
        pass
    children=bisect_masks(width,height,masks)
    return [path for child in children for path in
            write_factored_tree(rule,width,height,period,statorless,child,directory)]


def write_program(rule,width,period,statorless,directory=DIRECTORY,height=0,seam=False,factored=False,masks=()):
    digest,name=layer_identity(rule,width,period,statorless,height,seam,factored,masks)
    if height:
        layers,pairs=layered.schedule(rule,width,height,period,statorless,masks,tagged=seam)
        if factored:
            from transfer.factor import optimize
            layers,pairs=optimize(layers,pairs,height)
        code,edges=layered.program(layers,pairs)
    else:
        graph=compile_graph(rule,width,period,statorless)
        if graph["colors"]>32768:
            raise ValueError("transfer exceeds on-chip state capacity")
        code,edges=program(graph)
    joins=len(code)-edges
    if len(code)>MAX_WORDS:
        raise ValueError("program exceeds portable file size limit")
    if sys.byteorder!="little": code.byteswap()
    body=memoryview(code).cast("B")
    magic=FACTOR_MAGIC if factored else SEAM_MAGIC if seam else LAYER_MAGIC if height else MAGIC
    header=HEADER.pack(magic,width,period,statorless,height,
                       edges,joins,digest,hashlib.sha256(body).digest())
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/name
    with tempfile.NamedTemporaryFile(dir=directory,delete=False) as tmp:
        tmpname=tmp.name
        try:
            tmp.write(header);tmp.write(body)
        except BaseException:
            tmp.close();os.unlink(tmpname)
            raise
    try:
        os.replace(tmpname,path)
    finally:
        if os.path.exists(tmpname):os.unlink(tmpname)
    return path


def read_program(rule,width,period,statorless,directory=DIRECTORY,height=0,seam=False,factored=False,masks=()):
    digest,name=layer_identity(rule,width,period,statorless,height,seam,factored,masks)
    try:
        stream=(directory/name).open("rb")
    except FileNotFoundError:
        return None
    with stream:
        head=stream.read(HEADER.size)
        if len(head)!=HEADER.size: raise ValueError("incomplete row program header")
        ver,w,p,s,h,edges,joins,rule_hash,body_hash=HEADER.unpack(head)
        size=edges+joins
        magic=FACTOR_MAGIC if factored else SEAM_MAGIC if seam else LAYER_MAGIC if height else MAGIC
        if ((ver,w,p,s,h,rule_hash)!=(magic,width,period,statorless,height,digest) or
                min(edges,joins)==0 or (edges|joins)%16 or size>MAX_WORDS
                or os.fstat(stream.fileno()).st_size!=HEADER.size+size*8):
            raise ValueError("incompatible row program header")
        code=array("Q")
        code.fromfile(stream,size)
        if hashlib.sha256(memoryview(code).cast("B")).digest()!=body_hash:
            raise ValueError("row program checksum mismatch")
        if sys.byteorder!="little":code.byteswap()
        return code,edges


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("rule");ap.add_argument("width",type=int)
    ap.add_argument("--period",type=int,default=1,choices=(1,2))
    ap.add_argument("--statorless",action="store_true")
    ap.add_argument("--directory",type=Path,default=DIRECTORY)
    ap.add_argument("--layer-height",type=int,default=0)
    ap.add_argument("--seam",action="store_true",help="Attach runtime midpoint row labels")
    ap.add_argument("--factored",action="store_true",help="Share linear subexpressions within a transfer layer")
    ap.add_argument("--template",type=Path,help="JSON object with phase-zero on/off positions in the given width and height")
    args=ap.parse_args()
    if args.template:
        import json
        if not args.factored or not args.layer_height or args.seam:
            ap.error("--template requires --factored and --layer-height")
        spec=json.loads(args.template.read_text(encoding="utf8"))
        if not isinstance(spec,dict) or set(spec)-{"on","off"}:
            ap.error("--template expects an object with on/off coordinate lists")
        masks=layered.fixed_rows(spec,args.width,args.layer_height)
        w,h=sorted((args.width,args.layer_height))
    else:
        masks=()
        w,h=args.width,args.layer_height
    for phase in ([2,1] if args.period==2 and not args.statorless else [args.period]):
        if args.factored:
            if args.seam or not h:ap.error("--factored requires an untagged --layer-height")
            for path in write_factored_tree(args.rule,w,h,phase,args.statorless,masks,args.directory):print(path)
        else:print(write_program(args.rule,w,phase,args.statorless,args.directory,h,args.seam))
