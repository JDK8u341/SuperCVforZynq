"""Export every matching FPGA candidate as a little-endian, unsigned 32-bit ID."""
import argparse
import ctypes
import errno
import json
import math
import os
from pathlib import Path
import tempfile
import time

from life_search import BITFILE, Query, accelerator, configure


def native_pump():
    library = Path(__file__).with_name("libcapture.so")
    if not library.is_file():
        raise FileNotFoundError("Build on the board with: cc -std=c99 -O3 -fPIC -shared "
                                "fpga/capture.c -o fpga/libcapture.so")
    pump = ctypes.CDLL(str(library)).life_capture_slice
    word = ctypes.c_uint32
    pump.argtypes = [ctypes.c_void_p, ctypes.c_int, word, word, word, ctypes.POINTER(word)]
    pump.restype = ctypes.c_int
    return pump


def publish(temporary, output):
    """Atomically install a complete file, failing if another writer won."""
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is not None:
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p,
                           ctypes.c_uint]
        rename.restype = ctypes.c_int
        # Linux AT_FDCWD and RENAME_NOREPLACE.
        if rename(-100, os.fsencode(temporary), -100, os.fsencode(output), 1) == 0:
            return
        error = ctypes.get_errno()
        if error not in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
            raise OSError(error, os.strerror(error), str(output))
    # This fallback provides the same exclusion on filesystems with hard links.
    os.link(temporary, output)


def export_ids(query, output, bitfile=BITFILE, timeout=None):
    if timeout is not None and (not math.isfinite(timeout) or timeout <= 0):
        raise ValueError("timeout must be a finite, positive number of seconds")
    output = Path(output).absolute()
    if os.path.lexists(output):
        raise FileExistsError(errno.EEXIST, "output already exists", str(output))
    pump = native_pump()
    fd, temporary = tempfile.mkstemp(prefix=".life-ids-", suffix=".part", dir=output.parent)
    try:
        with os.fdopen(fd, "wb", buffering=0) as stream:
            with accelerator(bitfile) as (device, mhz):
                lanes = configure(device, query, count_only=False)
                regs = device.array.ctypes.data
                max_seconds = timeout
                if max_seconds is None:
                    # Account for a dense output file on SD as well as PL evolution.
                    max_seconds = (60 + query.count / 32768 +
                                   5 * query.count * (query.transient + query.period + 32) /
                                   (lanes * mhz * 1000000))
                started = time.monotonic()
                deadline = started + max_seconds
                records = 0
                try:
                    device.write(4, 1)
                    while True:
                        left = deadline - time.monotonic()
                        if left <= 0:
                            raise TimeoutError("FPGA export exceeded its time limit")
                        added = ctypes.c_uint32()
                        status = pump(regs, stream.fileno(), query.stride, lanes,
                                      min(100, math.ceil(left * 1000)), ctypes.byref(added))
                        if status < 0:
                            raise OSError(-status, os.strerror(-status))
                        records += added.value
                        if status == 1:
                            if time.monotonic() > deadline:
                                raise TimeoutError("FPGA export exceeded its time limit")
                            break
                    processed = device.read(0x2c)
                    hits = device.read(0x30)
                    if processed != query.count or hits != records:
                        raise RuntimeError(f"PL processed {processed}/{query.count}, "
                                           f"reported {hits} hits, wrote {records} IDs")
                finally:
                    if device.read(4) & 1:
                        device.write(4, 4)
            if os.fstat(stream.fileno()).st_size != records * 4:
                raise OSError(errno.EIO, "output size differs from the verified hit count")
            os.fsync(stream.fileno())
        publish(temporary, output)
        return dict(file=str(output), processed=processed, hits=records, bytes=4 * records,
                    seconds=time.monotonic() - started)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", type=Path, help="JSON feature query")
    parser.add_argument("output", type=Path, help="new file for little-endian uint32 seed IDs")
    parser.add_argument("--bitfile", type=Path, default=BITFILE)
    parser.add_argument("--timeout", type=float, help="maximum capture time in seconds")
    args = parser.parse_args()
    try:
        query = Query.from_dict(json.loads(args.query.read_text()))
        print(json.dumps(export_ids(query, args.output, args.bitfile, args.timeout), indent=2))
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"export_ids: {error}\n")


if __name__ == "__main__":
    main()
