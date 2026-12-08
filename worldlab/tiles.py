"""Caché LRU de teselas con presupuesto de bytes y cómputo deduplicado."""
from collections import OrderedDict
from concurrent.futures import Future
from dataclasses import dataclass
from threading import Lock


@dataclass(frozen=True)
class TemporaryTile:
    body: bytes


class TileCache:
    def __init__(self, cap=16 * 1024 * 1024, entries=2048):
        self.values = OrderedDict()
        self.pending = {}
        self.cap, self.entries, self.size = cap, entries, 0
        self.hits = self.misses = 0
        self.lock = Lock()

    def get(self, key, render):
        with self.lock:
            if key in self.values:
                self.hits += 1
                self.values.move_to_end(key)
                return self.values[key]
            job = self.pending.get(key)
            leader = job is None
            if leader:
                self.misses += 1
                job = self.pending[key] = Future()
        if not leader:
            return job.result()
        try:
            value = render()
            store = not isinstance(value, TemporaryTile)
            if not store:
                value = value.body
            with self.lock:
                if store and len(value) <= self.cap:
                    self.values[key] = value
                    self.size += len(value)
                    while self.size > self.cap or len(self.values) > self.entries:
                        _, old = self.values.popitem(last=False)
                        self.size -= len(old)
                del self.pending[key]
            job.set_result(value)
            return value
        except BaseException as exc:
            with self.lock:
                del self.pending[key]
            job.set_exception(exc)
            raise

    def info(self):
        with self.lock:
            return {"bytes": self.size, "entries": len(self.values), "hits": self.hits, "misses": self.misses}
