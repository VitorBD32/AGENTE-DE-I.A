import threading
from collections import defaultdict
from typing import DefaultDict, List, Dict

_metrics_lock = threading.Lock()
metrics: DefaultDict[str, List[float]] = defaultdict(list)


def record_time(operation: str, duration: float) -> None:
    with _metrics_lock:
        metrics[operation].append(float(duration))


def report() -> Dict[str, Dict[str, float]]:
    snapshot: Dict[str, Dict[str, float]] = {}
    with _metrics_lock:
        for op, times in metrics.items():
            if not times:
                snapshot[op] = {"avg": 0.0, "count": 0}
                continue
            avg = sum(times) / len(times)
            snapshot[op] = {"avg": round(avg, 4), "count": len(times)}
    return snapshot


def reset() -> None:
    with _metrics_lock:
        metrics.clear()
