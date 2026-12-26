import time
from collections import defaultdict
from threading import Lock

from fastapi import HTTPException

# shortcut: in-process fixed-window counters, fine for a single-worker deploy; move to
# Redis (or a shared store) if the API ever runs with more than one worker process.
_lock = Lock()
_hits: dict[tuple[str, str], list[float]] = defaultdict(list)


def check(bucket: str, key: str, max_requests: int, window_seconds: float):
    now = time.monotonic()
    full_key = (bucket, key)
    with _lock:
        hits = [t for t in _hits[full_key] if now - t < window_seconds]
        if len(hits) >= max_requests:
            raise HTTPException(status_code=429, detail="Too many requests, try again later")
        hits.append(now)
        _hits[full_key] = hits
