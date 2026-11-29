"""On-chip count queries with changing isotropic rules and no per-rule search graph."""
from array import array
from contextlib import contextmanager
import ctypes as C
from pathlib import Path
import threading

from transfer.search import _mmio,hardware,validate
from transfer.signatures import MODES,flip_mask

BITFILE = Path(__file__).resolve().parent/"output"/"signature.bit"
U32P = C.POINTER(C.c_uint32)

class _Batch(C.Structure):
    _fields_=[("register",C.c_void_p),("count",C.c_uint32),("commands",U32P),
              ("answers",U32P),("cycles",U32P)]


def encode(rule,width,height,period=1,statorless=False):
    validate(width,height,period,statorless)
    if width!=height or (width,period) not in MODES:
        raise ValueError("signature overlay supports 3x3 P1/P2 and 4x4 P1")
    mask=flip_mask(rule)
    mode=MODES.index((width,period))+(4 if statorless else 0)
    return [(mask>>(32*k))&0xffffffff for k in range(4)]+[mode]


@contextmanager
def session(bitfile=BITFILE):
    library=C.CDLL(str(Path(__file__).with_name("libtransfer_mmio.so")))
    submit=library.signature_batch
    submit.argtypes=[C.c_void_p,U32P,C.c_uint32,U32P,U32P]
    submit.restype=C.c_int
    with hardware(bitfile,0x53494731) as (device,overlay):
        register=C.c_void_p(device.array.ctypes.data)
        active=True
        lock=threading.RLock()
        def prepare(words):
            if not words or len(words)%5 or words.itemsize!=4:
                raise ValueError("expected complete five-word rule queries")
            count=len(words)//5
            if any(m not in (0,1,2,5) for m in words[4::5]):
                raise ValueError("unsupported signature mode")
            # Copy descriptors so concurrent caller mutation cannot change a submitted rule.
            commands=(C.c_uint32*len(words)).from_buffer_copy(words)
            answers=(C.c_uint32*count)()
            cycles=(C.c_uint32*count)()
            batch=_Batch(register,count,commands,answers,cycles)
            def run():
                with lock:
                    if not active:
                        raise RuntimeError("signature session closed")
                    if _mmio:
                        return _mmio.run_batch(batch)
                    code=submit(register,commands,count,answers,cycles)
                    if code: raise IOError("signature core failed with code {}".format(code))
                    return list(answers),list(cycles)
            return run
        try:
            yield prepare
        finally:
            with lock:
                active=False
                if device.read(4)&1: overlay.download()


def search(spec):
    if (set(spec)-{"rule","width","height","period","statorless","count_only","limit"}
            or spec.get("count_only") is not True):
        raise ValueError("signature overlay accepts count_only=true, rule, dimensions, period and statorless")
    if type(spec.get("limit",0))!=int or spec.get("limit",0)!=0:
        raise ValueError("limit is only meaningful for witness enumeration")
    rule=spec.get("rule","B3/S23")
    words=array("I",encode(rule,spec.get("width"),spec.get("height"),spec.get("period",1),
                           spec.get("statorless",False)))
    with session() as prepare:
        answers,cycles=prepare(words)()
    yield dict(type="summary",engine="pl-rule-signatures",rule=rule,solutions=answers[0],
               exhaustive=True,stop="complete",active_cycles=cycles[0])
