"""Exact count and minimum orbit inside a reusable template domain."""
import argparse
from array import array
from contextlib import contextmanager, ExitStack
from functools import partial, lru_cache
import ctypes as C
import json
from pathlib import Path
import threading
from time import perf_counter

from transfer.frontier import masks, rule_bytes, rule_words
from transfer.orbit_pipe import encode
from transfer.orbit_split import partition
from transfer.search import hardware, _mmio

BITFILE = Path(__file__).with_name("output") / "orbit_cubes.bit"
DMA_BITFILE = BITFILE.with_name("orbit_cubes_dma.bit")
RESIDENT_BITFILE = BITFILE.with_name("orbit_resident_mmcm.bit")
if not (RESIDENT_BITFILE.is_file() and RESIDENT_BITFILE.with_suffix(".hwh").is_file()):
    RESIDENT_BITFILE = BITFILE.with_name("orbit_resident.bit")
COMPILER = Path(__file__).with_name("liborbit_reference.so")
U = C.c_uint32
W = C.c_uint64


@lru_cache(maxsize=32)
def _identity(rule):
    return all(v==0xffff0000 for v in rule_words(rule))


class _Pair(C.Structure):
    _fields_ = [("count", W), ("minimum", W)]


@lru_cache(maxsize=8)
def _library(path):
    lib = C.CDLL(str(Path(path).resolve()))
    lib.cubes_compile.argtypes = [C.c_char_p, U, W, W, W, W, C.POINTER(C.c_void_p)]
    lib.cubes_compile.restype = C.c_int
    lib.cubes_export.argtypes = [C.c_void_p, C.POINTER(C.c_void_p)] + [C.POINTER(W)]*3
    lib.cubes_export.restype = U
    lib.cubes_free.argtypes = [C.c_void_p]
    lib.cubes_free.restype = None
    lib.cubes_query.argtypes = [C.c_void_p, W, W, C.POINTER(_Pair)]
    lib.cubes_query.restype = C.c_int
    lib.cubes_batch_open.argtypes = [C.c_void_p, U]
    lib.cubes_batch_open.restype = C.c_void_p
    lib.cubes_batch_free.argtypes = [C.c_void_p]
    lib.cubes_batch_free.restype = None
    lib.cubes_batch.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, U, W]
    lib.cubes_batch.restype = C.c_int
    return lib

@lru_cache(maxsize=8)
def _capture_library(path):
    lib=_library(path)
    lib.pipe_open.argtypes=[C.c_char_p]
    lib.pipe_open.restype=C.c_void_p
    lib.pipe_free.argtypes=[C.c_void_p]
    lib.pipe_free.restype=None
    lib.cubes_capture.argtypes=[C.c_void_p,U,W,W,U,W,U,C.POINTER(C.c_void_p),C.POINTER(U)]
    lib.cubes_capture.restype=C.c_int
    return lib


@contextmanager
def _domain_session(domain, *, library=None, bitfile=None, max_nodes=4000000, builder="software",
                    device=None, compiler_cache=None):
    """Compile once. Each query supplies additional on/off constraints on phase zero."""
    rule, mode, fixed_on, fixed_off, domain_size = encode(domain)
    rule_words(rule)
    w, h = mode & 15, (mode >> 4) & 15
    if type(max_nodes) != int or not 1 <= max_nodes < 1 << 64:
        raise ValueError("max_nodes must be a positive 64-bit integer")
    if builder not in ("software", "pl", "pl-direct", "pl-split", "capture", "capture-direct", "capture-split"):
        raise ValueError("unknown orbit compiler")
    on_board = library is None
    capture = builder!="software"
    if library is not None and builder.startswith("pl"):
        raise ValueError("use capture, capture-direct or capture-split with a desktop library")
    force_direct = builder.endswith("-direct")
    force_split = builder.endswith("-split")
    automatic = builder in ("pl","capture")
    if force_direct and domain_size>1<<24:
        raise ValueError("direct capture supports at most 24 free cells")
    stationary12 = mode>>12==0 and ((mode>>8)&7) in (1,2)
    if force_split and (not stationary12 or domain_size>1<<20):
        raise ValueError("split capture requires stationary P1/P2 and at most 20 free cells")
    with ExitStack() as stack:
        setup_seconds = compile_seconds = 0
        page = None
        if on_board:
            if bitfile is None:
                if capture:bitfile=RESIDENT_BITFILE
                else:bitfile = DMA_BITFILE if DMA_BITFILE.is_file() and DMA_BITFILE.with_suffix(".hwh").is_file() else BITFILE
            start = perf_counter()
            reg, overlay = device if device is not None else stack.enter_context(hardware(bitfile, 0x43554238))
            address = reg.array.ctypes.data
            flags = reg.read(56)
            has_dma = bool(flags&1)
            setup_seconds += perf_counter()-start
            if capture and not flags&2:raise ValueError("selected overlay lacks the PL compiler")
        source = "software"
        count = None
        build_cycles = build_pairs = 0
        start = perf_counter()
        # A rule without births that preserves a live cell for every possible
        # local neighbourhood has a one-cube P1 cover. Avoid materializing
        # singleton witnesses when the symbolic compiler can prove this.
        if capture and not (automatic and _identity(rule)) and domain_size<=min(max_nodes,1<<24):
            projected = force_split or (automatic and stationary12 and 512<=domain_size<=1<<20)
            split = partition(mode,fixed_on,fixed_off) if projected else 0
            if on_board:
                reuse = compiler_cache is not None and compiler_cache.get("pl_rule")==rule
                table = b"" if reuse else (U*16)(*rule_words(rule))
                try:
                    count, build_cycles, a, b = _mmio.cube_compile_pl(
                        address,mode,domain_size,int(projected),fixed_on,fixed_off,split,table)
                except BaseException:
                    if compiler_cache is not None:compiler_cache.pop("pl_rule",None)
                    if reg.read(4)&1:overlay.download()
                    raise
                if compiler_cache is not None:compiler_cache["pl_rule"]=rule
            else:
                lib = _capture_library(library)
                if compiler_cache is not None and compiler_cache.get("rule")==rule:
                    plan=compiler_cache["plan"]
                else:
                    plan=lib.pipe_open(rule_bytes(rule))
                    if not plan:raise RuntimeError("desktop rule initialization failed")
                    if compiler_cache is None:stack.callback(lib.pipe_free,plan)
                    else:
                        previous=compiler_cache.get("plan")
                        if previous:compiler_cache["free"](previous)
                        compiler_cache.update(rule=rule,plan=plan,free=lib.pipe_free)
                handle=C.c_void_p()
                totals=(U*3)()
                rc=lib.cubes_capture(plan,mode,fixed_on,fixed_off,domain_size,split,int(projected),
                                     C.byref(handle),totals)
                if rc:raise RuntimeError("desktop witness capture failed ({})".format(rc))
                count,a,b=totals
                if handle:stack.callback(lib.cubes_free,handle)
            build_pairs=a*b if projected else domain_size
            source = ("pl" if on_board else "desktop") + ("-split" if projected else "-direct")
            if count<=16384:
                n=count
                proj=(1<<bin(split).count("1"))+(domain_size>>bin(split).count("1")) if projected else 0
                stats=dict(cubes=n,nodes=proj+build_pairs,projections=proj,pairs=build_pairs)
        if count is None or count>16384:
            if force_direct or force_split:
                if count is None:raise RuntimeError("capture exceeds the candidate budget")
                raise RuntimeError("capture exceeds the 16384-witness capacity")
            source="software" if not capture else "software-fallback"
            lib = _library(library or COMPILER)
            handle = C.c_void_p()
            split = partition((mode & 255) | 256, fixed_on, fixed_off) if 256 <= domain_size <= 1 << 20 else 0
            status = lib.cubes_compile(rule_bytes(rule), mode, fixed_on, fixed_off, max_nodes, split, C.byref(handle))
            if status:
                reasons = {-1: "invalid domain", -2: "compilation node budget exceeded",
                           -3: "cover exceeds 16384 cubes", -4: "compiler allocation or device setup failed"}
                raise RuntimeError(reasons.get(status, "cube compiler failed"))
            stack.callback(lib.cubes_free, handle)
            data,nodes,projections,pairs=C.c_void_p(),W(),W(),W()
            n=lib.cubes_export(handle,C.byref(data),C.byref(nodes),C.byref(projections),C.byref(pairs))
            stats=dict(cubes=n,nodes=nodes.value,projections=projections.value,pairs=pairs.value)
            compile_seconds=perf_counter()-start
            if on_board:
                start=perf_counter()
                # AXI upload words 16..20 share addresses with builder rule
                # words. Invalidate the rule tag before changing any of them.
                if compiler_cache is not None:compiler_cache.pop("pl_rule",None)
                _mmio.cube_load(address,C.string_at(data,16*n))
                setup_seconds+=perf_counter()-start
        else:compile_seconds=perf_counter()-start
        lock = threading.Lock()
        active = [True]
        box = sum(((1 << w)-1) << (8*y) for y in range(h))

        def prepare(pins):
            if not isinstance(pins, dict) or set(pins)-{"on", "off"}:
                raise ValueError("expected additional on/off coordinates")
            on, off = masks(pins, w, h)
            return prepare_masks(on, off)

        def prepare_masks(on, off):
            if (type(on) != int or type(off) != int or min(on, off) < 0 or
                    (on|off)&~box or on&off):
                raise ValueError("invalid query pins")
            size = 0 if (fixed_on&off)|(fixed_off&on) else 1 << bin(box&~(fixed_on|fixed_off|on|off)).count("1")
            if library is None:
                keys=("count","minimum","cycles")
                result=dict.fromkeys(keys)
                result.update(candidates=size,exhaustive=True)
                return partial(_mmio.cube_prepared,address,on,off,active,result,keys,lock.acquire,lock.release)
            def run():
                with lock:
                    if not active[0]:
                        raise RuntimeError("cube session is closed")
                    out = _Pair()
                    if lib.cubes_query(handle, on, off, C.byref(out)):
                        raise RuntimeError("desktop cube query failed")
                return dict(count=out.count, minimum=out.minimum or None, candidates=size, exhaustive=True, cycles=None)
            return run

        def batch(capacity):
            """Return mutable on/off pairs and a callable yielding count/minimum pairs."""
            nonlocal page
            if type(capacity) != int or not 1 <= capacity <= 65536:
                raise ValueError("batch length must be in 1..65536")
            inputs = memoryview(array("Q", [0])*(capacity*2))
            outputs = memoryview(array("Q", [0])*(capacity*2))
            with lock:
                if not active[0]:raise RuntimeError("cube session is closed")
                if library is not None:
                    plan = lib.cubes_batch_open(handle, capacity)
                    if not plan:raise RuntimeError("batch allocation failed")
                    stack.callback(lib.cubes_batch_free, plan)
                    src = C.addressof(W.from_buffer(inputs))
                    dst = C.addressof(W.from_buffer(outputs))
                elif has_dma and capacity >= 8:
                    from pynq import allocate
                    from pynq.pl_server.xrt_device import XrtMemory
                    if page is None:
                        page = allocate(shape=(4096,), dtype="u1", cacheable=0)
                        stack.callback(page.freebuffer)
                    physical = int(page.device_address)
                    if physical & 4095 or physical > 0xffffffff:
                        raise ValueError("expected page-aligned 32-bit DMA address")
                    driver = Path("/sys/class/drm/renderD128/device/driver")
                    coherent = isinstance(getattr(page,"memory",None),XrtMemory) and driver.resolve().name=="zocl-drm"
                    chunks = [(min(128,capacity-first),inputs[2*first:2*(first+128)],outputs[2*first:2*(first+128)])
                              for first in range(0,capacity,128)]
                    flush, invalidate = page.flush, page.invalidate
            def run():
                with lock:
                    if not active[0]:raise RuntimeError("cube session is closed")
                    if library is None and has_dma and capacity >= 8:
                        for length,source,target in chunks:
                            _mmio.cube_dma_batch(address,physical,length,box,source,target,page,coherent,flush,invalidate)
                    elif library is None:
                        _mmio.cube_batch(address,box,inputs,outputs)
                    else:
                        status = lib.cubes_batch(plan,src,dst,capacity,box)
                        if status==-1:raise ValueError("invalid query pins")
                        if status:raise RuntimeError("desktop cube batch failed")
                    return outputs
            return inputs, run

        prepare.masks = prepare_masks
        prepare.batch = batch
        if on_board and hasattr(_mmio,"cube_coordinates_query"):
            keys=("count","minimum","cycles","on","off","candidates")
            prototype=dict(count=None,minimum=None,cycles=None,candidates=None,exhaustive=True)
            prepare.query=partial(_mmio.cube_coordinates_query,address,box,fixed_on,fixed_off,
                                  active,prototype,keys,lock.acquire,lock.release)
        elif not on_board:
            def query(pins):
                if not isinstance(pins,dict) or set(pins)-{"on","off"}:
                    raise ValueError("expected additional on/off coordinates")
                on,off=masks(pins,w,h)
                out=_Pair()
                with lock:
                    if not active[0]:raise RuntimeError("cube session is closed")
                    if lib.cubes_query(handle,on,off,C.byref(out)):raise RuntimeError("desktop cube query failed")
                size=0 if (fixed_on&off)|(fixed_off&on) else 1 << bin(box&~(fixed_on|fixed_off|on|off)).count("1")
                return dict(count=out.count,minimum=out.minimum or None,candidates=size,exhaustive=True,cycles=None)
            prepare.query=query
        else:prepare.query=lambda pins:prepare(pins)()
        prepare.stats = dict(stats, builder=source, build_cycles=build_cycles, hardware_pairs=build_pairs,
                             compile_s=compile_seconds, setup_s=setup_seconds)
        try:
            yield prepare
        finally:
            with lock:
                active[0] = False
                if library is None and reg.read(4)&1:
                    overlay.download()


def session(domain, *, library=None, bitfile=None, max_nodes=4000000, builder="software"):
    """Compile one domain and retain its index for synchronous template queries."""
    return _domain_session(domain,library=library,bitfile=bitfile,max_nodes=max_nodes,builder=builder)


@contextmanager
def compiler_session(*,library=None,bitfile=RESIDENT_BITFILE):
    """Keep the device open across builds. Rebuilding retires the prior index and its callables."""
    with ExitStack() as outer:
        device=outer.enter_context(hardware(bitfile,0x43554238)) if library is None else None
        current=ExitStack()
        compiler_cache={}
        build_lock=threading.Lock()
        closed=False
        def build(domain, *, builder="capture", max_nodes=4000000):
            with build_lock:
                if closed:raise RuntimeError("resident compiler is closed")
                current.close()
                ctx=_domain_session(domain,library=library,bitfile=bitfile,max_nodes=max_nodes,
                                    builder=builder,device=device,compiler_cache=compiler_cache)
                return current.enter_context(ctx)
        try:yield build
        finally:
            with build_lock:
                closed=True
                current.close()
                if compiler_cache.get("plan"):compiler_cache["free"](compiler_cache["plan"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("domain", type=Path)
    parser.add_argument("--pins", type=Path, help="JSON list of additional {on,off} templates")
    parser.add_argument("--library", type=Path, help="CPU or CUDA orbit_reference library")
    parser.add_argument("--bitfile", type=Path, help="Use a specific timing-qualified cube overlay")
    parser.add_argument("--max-nodes", type=int, default=4000000)
    parser.add_argument("--builder", choices=("software","pl","pl-direct","pl-split","capture","capture-direct","capture-split"), default="software")
    args = parser.parse_args()
    pins = json.loads(args.pins.read_text()) if args.pins else [{}]
    if not isinstance(pins, list):
        parser.error("--pins must contain a list")
    with session(json.loads(args.domain.read_text()), library=args.library, bitfile=args.bitfile, max_nodes=args.max_nodes, builder=args.builder) as prepare:
        print(json.dumps(dict(cover=prepare.stats, results=[prepare.query(p) for p in pins])))


if __name__ == "__main__":
    main()
