"""Interactive, binary-pipe count API for independent one-generation features."""
from pathlib import Path
import struct
import subprocess
import sys
import threading
from general.prepared import local_layout
from general.search import parse


class _LayoutOnly:
    def prepare_local(self,cells):
        return cells


class LocalCounterService:
    """Prepare the coordinates once, then change the live/dead mask per request."""
    def __init__(self,spec,executable=None,profile=False):
        plan=local_layout(parse(spec),_LayoutOnly())
        if plan is None:
            raise ValueError("requires one to 64 independent next-generation live/dead observations")
        if plan._ignored>32768:
            raise ValueError("binary service supports at most 32768 uninvolved initial bits")
        self.sites=plan.sites
        self._default=plan._default
        self._lock=threading.Lock()
        self._profile=bool(profile)
        self.native_seconds=None
        unknown=plan._ignored+sum(c.unknown+(c.center==2) for c in plan._cells)
        self._reply_bytes=4*(unknown//32+1)
        data=struct.pack("<4sII",b"GLQ1",len(self.sites),plan._ignored)+b"".join(
            bytes((c.known,c.unknown,c.center)) for c in plan._cells)
        if executable is None:
            executable=Path(__file__).with_name("life-local.exe" if sys.platform=="win32" else "life-local")
        self._proc=subprocess.Popen([str(executable)]+(["--profile-native"] if profile else []),
                                    stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        try:
            self._proc.stdin.write(data);self._proc.stdin.flush()
            if self._proc.stdout.read(1)!=b"R": raise RuntimeError("local engine rejected geometry")
        except BaseException:
            self.close()
            raise

    def count(self,template_bits=None):
        bits=self._default if template_bits is None else template_bits
        if type(bits) is not int or not 0<=bits<1<<len(self.sites):
            raise ValueError("template bits exceed prepared sites")
        with self._lock:
            p=self._proc
            if p is None: raise RuntimeError("local engine is closed")
            p.stdin.write(struct.pack("<Q",bits));p.stdin.flush()
            payload=p.stdout.read(self._reply_bytes)
            if len(payload)!=self._reply_bytes: raise RuntimeError("local engine returned a truncated count")
            if self._profile:
                timing=p.stdout.read(8)
                if len(timing)!=8: raise RuntimeError("local engine returned a truncated time")
                self.native_seconds=struct.unpack("<Q",timing)[0]*1e-9
            return int.from_bytes(payload,"little")

    def close(self):
        with self._lock:
            p=self._proc
            if p is None: return
            self._proc=None
            try:
                p.stdin.close()
            finally:
                p.stdout.close()
                if p.wait()!=0: raise RuntimeError("local engine exited with an error")

    def __enter__(self): return self
    def __exit__(self,*_): self.close()
