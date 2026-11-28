"""Measure full Python call latency and the synchronous native transaction."""
import statistics
import time

def measure(invoke, hits, checksum, field="batch_seconds"):
    def sample():
        start=time.perf_counter_ns()
        result=invoke()
        wall=(time.perf_counter_ns()-start)*1e-9
        signature=(result["hits"],result["sum_ids"]) if field else result
        if signature!=(hits,checksum):
            raise RuntimeError("incorrect search result")
        return wall,result[field] if field else None
    deadline=time.monotonic()+.25
    warm=0
    while time.monotonic()<deadline:
        sample()
        warm+=1
    rows=[sample() for _ in range(51)]
    wall,native=map(list,zip(*rows))
    if not field:
        return dict(warmup_rounds=warm,wall_seconds=wall,median_wall_seconds=statistics.median(wall),
                    hits=hits,sum_ids=checksum)
    return dict(warmup_rounds=warm,wall_seconds=wall,native_seconds=native,
                median_wall_seconds=statistics.median(wall),
                median_native_seconds=statistics.median(native),hits=hits,sum_ids=checksum)
