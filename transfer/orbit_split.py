"""Split-domain search for bounded stationary P1/P2 orbits with up to 20 free cells."""
from contextlib import contextmanager, ExitStack
import ctypes as C
from pathlib import Path
import threading
from functools import lru_cache, partial

from transfer.frontier import rule_bytes, rule_words
from transfer.orbit_pipe import encode
from transfer.search import hardware, _mmio

BITFILE = Path(__file__).with_name("output") / "orbit_split.bit"
TERNARY_BITFILE = BITFILE.with_name("orbit_ternary4.bit")


@lru_cache(maxsize=32)
def ternary_rule(rule):
    """Shannon expansion: each unknown digit is the union of its two completions."""
    values = bytearray(rule_bytes(rule))
    for digit in range(9):
        stride = 3**digit
        expanded = bytearray(len(values)*3//2)
        for src in range(0, len(values), 2*stride):
            dst = (src//2)*3
            lo, hi = values[src:src+stride], values[src+stride:src+2*stride]
            expanded[dst:dst+2*stride] = lo+hi
            expanded[dst+2*stride:dst+3*stride] = bytes(a if a==b else 2 for a,b in zip(lo,hi))
        values = expanded
    return bytes(values)


@lru_cache(maxsize=32)
def packed_ternary_rule(rule):
    if hasattr(_mmio,"orbit_ternary_pack"):
        return _mmio.orbit_ternary_pack(rule_bytes(rule))
    data = ternary_rule(rule)
    words = [sum(t<<(2*j) for j,t in enumerate(data[i:i+16])) for i in range(0,len(data),16)]
    return (C.c_uint32*len(words))(*words)


class _Descriptor(C.Structure):
    _fields_ = [("reg", C.c_void_p), ("mode", C.c_uint32), ("on", C.c_uint64),
                ("off", C.c_uint64), ("partition", C.c_uint64)]


class _Result(C.Structure):
    _fields_ = [("count", C.c_uint64), ("minimum", C.c_uint64),
                ("a", C.c_uint32), ("b", C.c_uint32)]


@lru_cache(maxsize=256)
def partition(mode, on, off):
    if mode >> 12 or (mode >> 8) & 7 not in (1, 2):
        raise ValueError("split search requires a stationary P1 or P2 template")
    width, height = mode & 15, (mode >> 4) & 15
    row_mask=(1<<width)-1
    free=sum(row_mask<<(8*y) for y in range(height))&~(on|off)
    if bin(free).count("1")>20:raise ValueError("split search supports at most 20 free cells")
    cells=[]
    while free:
        low=free&-free
        cells.append(low.bit_length()-1)
        free^=low
    if len(cells) < 2:
        return 0
    # Keep whole rows or columns together on the longest spatial axis.
    by_x = max(k%8 for k in cells)-min(k%8 for k in cells) > (max(cells)//8-min(cells)//8)
    coord = (lambda k: k%8) if by_x else (lambda k: k//8)
    cells.sort(key=coord)
    cuts = range(max(1, len(cells)-10), min(10, len(cells)-1)+1)
    cut = min(cuts, key=lambda i: (2*abs(2*i-len(cells)) + 5*(coord(cells[i-1])==coord(cells[i])), i))
    return sum(1 << k for k in cells[:cut])


@contextmanager
def session(*, bitfile=None, library=None, workers=1, ternary=False):
    if type(workers) != int or not 1 <= workers <= 64:
        raise ValueError("workers must be 1..64")
    with ExitStack() as stack:
        handles = {}
        lock = threading.Lock()
        closed = False
        loaded = None
        resident = [None]
        if library is None:
            if workers != 1:
                raise ValueError("workers selects CPU workers")
            path = bitfile or (TERNARY_BITFILE if ternary else BITFILE)
            reg, overlay = stack.enter_context(hardware(path, 0x54524932 if ternary else 0x53504c32))
            address = reg.array.ctypes.data
            submit = _mmio.orbit_split_search
        else:
            lib = C.CDLL(str(Path(library).resolve()))
            lib.pipe_open.argtypes = [C.c_char_p]
            lib.pipe_open.restype = C.c_void_p
            lib.pipe_free.argtypes = [C.c_void_p]
            lib.pipe_free.restype = None
            search = lib.ternary_search if ternary else lib.split_search
            search.argtypes = [C.c_void_p, C.c_uint32, C.c_uint64, C.c_uint64,
                               C.c_uint64, C.c_uint32, C.POINTER(_Result)]
            search.restype = C.c_int
            if ternary:
                lib.ternary_init.argtypes = [C.c_void_p,C.c_char_p]
                lib.ternary_init.restype = C.c_int

        def prepare(spec):
            rule, mode, on, off, domain = encode(spec)
            words = rule_words(rule)
            packed = packed_ternary_rule(rule) if ternary and library is None else None
            binary = (C.c_uint32*16)(*words) if packed is not None else None
            mask = partition(mode, on, off)
            desc = _Descriptor(address, mode, on, off, mask) if library is None else None
            with lock:
                if closed:
                    raise RuntimeError("split session is closed")
                if library is not None and rule not in handles:
                    handle = lib.pipe_open(rule_bytes(rule))
                    if not handle:
                        raise RuntimeError("failed to initialize desktop rule")
                    handles[rule] = handle
                    stack.callback(lib.pipe_free, handle)
                    if ternary and lib.ternary_init(handle,ternary_rule(rule)):
                        del handles[rule]
                        raise RuntimeError("failed to load desktop ternary rule")

            def run():
                nonlocal loaded
                with lock:
                    if closed:
                        raise RuntimeError("split session is closed")
                    if library is None:
                        if rule != loaded:
                            loaded = None
                            resident[0] = None
                            if packed is not None:
                                _mmio.orbit_ternary_load(address,packed,binary)
                            else:
                                for i, word in enumerate(words):
                                    reg.write(64+4*i, word)
                            loaded = rule
                        try:
                            count, minimum, a, b, cycles = submit(desc, resident[0] is desc)
                        except BaseException:
                            resident[0] = None
                            raise
                        resident[0] = desc
                    else:
                        out = _Result()
                        if search(handles[rule], mode, on, off, mask, workers, C.byref(out)):
                            raise RuntimeError("desktop split search failed")
                        count, minimum, a, b, cycles = out.count, out.minimum, out.a, out.b, None
                return dict(count=count, minimum=minimum or None, candidates=domain, exhaustive=True,
                            tested_pairs=a*b, list_sizes=(a,b), cycles=cycles)
            if ternary and library is None:
                keys=("count","minimum","tested_pairs","list_sizes","cycles")
                base=dict.fromkeys(keys)
                base.update(candidates=domain,exhaustive=True)
                return partial(_mmio.split_prepared,resident,desc,base,keys,lock.acquire,lock.release,run)
            return run
        try:
            yield prepare
        finally:
            with lock:
                closed = True
                resident[0] = None
                if library is None and reg.read(4)&1:
                    overlay.download()
