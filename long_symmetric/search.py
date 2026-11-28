"""PYNQ session for the transpose-orbit period-two precursor overlay."""
from contextlib import contextmanager
import ctypes as ct
from pathlib import Path
import time

from life_search import _overlay, board_clock_mhz
from long_search.search import LongSession, supports

DEFAULT = Path(__file__).resolve().parent / "output" / "long.bit"
D4 = Path(__file__).resolve().parent / "d4" / "output" / "long.bit"


def preferred():
    return D4 if D4.is_file() and D4.with_suffix(".hwh").is_file() else DEFAULT


def available():
    selected=preferred()
    return selected.is_file() and selected.with_suffix(".hwh").is_file()


class OrbitSession(LongSession):
    def __init__(self,dev,mhz):
        super().__init__(dev,mhz)
        lib=Path(__file__).with_name("liborbit.so")
        self.native=None
        if lib.is_file():
            self.native=ct.CDLL(str(lib)).orbit_count
            self.native.argtypes=[ct.c_void_p,ct.c_uint32,ct.c_uint32,ct.c_double,ct.POINTER(ct.c_uint64)]
            self.native.restype=ct.c_int
            self.address=dev.array.ctypes.data

    def _scan(self,count,horizon,capture):
        if capture or self.native is None:
            return super()._scan(count,horizon,capture)
        # Even a short prefix traverses the whole geometric domain.
        reps=(43*(1<<17)) if self.signature==0x44344f31 else 32*1024*1025//2
        timeout=2+reps*(horizon+14)/(self.lanes*self.mhz*1e6)*2
        words=(ct.c_uint64*3)()
        status=self.native(self.address,count,horizon,timeout,words)
        if status==-2:raise TimeoutError("orbit search timed out")
        if status:raise RuntimeError("unexpected orbit core identity or busy state")
        return words[0],words[1],words[2],[]

    def run(self,q,sample_limit=0):
        row = super().run(q,sample_limit)
        if self.signature==0x44344f31:
            row["engine"] = "fpga-d4-orbits"
            row["representatives"] = 43*(1<<17)
        else:
            row["engine"] = "fpga-transpose-orbits"
            row["possible_orbits"] = 32*1024*1025//2
        return row


@contextmanager
def session(bitfile=None):
    import fcntl
    from pynq import MMIO
    bitfile = Path(bitfile or preferred()).resolve()
    with open("/tmp/pynq-life-search.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        ov=_overlay(bitfile,bitfile.stat().st_mtime_ns,bitfile.with_suffix(".hwh").stat().st_mtime_ns)
        if not ov.is_loaded():
            ov.download()
        ip=ov.ip_dict["long_search_0"]
        dev=MMIO(ip["phys_addr"],ip["addr_range"])
        signature=dev.read(0)
        if signature not in (0x53594d32,0x44344f31) or dev.read(48)!=32:
            raise RuntimeError("orbit accelerator not found")
        if dev.read(4)&1:
            dev.write(4,4)
        impl=OrbitSession(dev,board_clock_mhz())
        impl.signature=signature
        try:
            yield impl
        finally:
            with impl.lock:
                impl.dev=None


def search(q,sample_limit=0):
    start=time.perf_counter()
    with session() as impl:
        result=impl.run(q,sample_limit)
    result["request_seconds"]=time.perf_counter()-start
    return result
