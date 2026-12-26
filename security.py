"""Простая защита от потока запросов с одного адреса."""

import threading
import time

WINDOW_SECONDS = 60
MAX_REQUESTS = 600
MAX_ADDRESSES = 10000

_lock = threading.Lock()
_hits = {}


def allow(address, now=None):
    now = time.monotonic() if now is None else now

    with _lock:
        if len(_hits) >= MAX_ADDRESSES:
            _hits.clear()

        start, count = _hits.get(address, (now, 0))

        if now - start >= WINDOW_SECONDS:
            start, count = now, 0

        _hits[address] = (start, count + 1)

        return count < MAX_REQUESTS
