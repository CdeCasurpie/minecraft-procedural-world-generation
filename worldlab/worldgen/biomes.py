"""Los seis campos, cuantización Java y distancia a cajas climáticas."""
from __future__ import annotations

import json
from pathlib import Path
import numpy as np

from ..core import FIELDS, JAR_SHA1, VERSION
from .density import Evaluation


def quart(v):
    return (np.asarray(v, dtype=np.int64) // 4) * 4


def quantize(values):
    return np.trunc(np.asarray(values, dtype=np.float32) * np.float32(10000)).astype(np.int64)


def sample_fields(router, x, y, z):
    ctx = Evaluation(quart(x), quart(y), quart(z))
    return np.stack([ctx.result(router[name]) for name in FIELDS], axis=-1)


class Biomes:
    def __init__(self, labels, lo, hi, offsets):
        self.names = np.asarray(labels, dtype=object)
        self.lo, self.hi = np.asarray(lo, dtype=np.int64), np.asarray(hi, dtype=np.int64)
        self.penalty = np.square(np.asarray(offsets, dtype=np.int64))

    @classmethod
    def load(cls, path: Path):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] != VERSION or data["jar_sha1"] != JAR_SHA1 or data["preset"] != "minecraft:normal":
            raise ValueError("Tabla de biomas no coincide con el JAR 26.3 normal")
        rows = data["entries"]
        if not 1 <= len(rows) <= 10000 or any(len(row) != 14 for row in rows):
            raise ValueError("Tabla climática inválida")
        return cls([p[0] for p in rows], [p[1:13:2] for p in rows], [p[2:13:2] for p in rows],
                   [p[13] for p in rows])

    def lookup(self, climate):
        """Exact nearest-box metric. Ties choose first source row, not Java R-tree order."""
        shape = climate.shape[:-1]
        points, inverse = np.unique(quantize(climate).reshape(-1, 6), axis=0, return_inverse=True)
        output = np.empty(len(points), dtype=np.int64)
        # Bound temporary arrays. Distances on each axis are accumulated separately.
        for start in range(0, len(points), 64):
            sample = points[start:start+64]
            distance = np.broadcast_to(self.penalty, (len(sample), len(self.names))).copy()
            for axis in range(6):
                v = sample[:, axis, None]
                delta = np.maximum(np.maximum(self.lo[:, axis] - v, v - self.hi[:, axis]), 0)
                distance += delta * delta
            output[start:start+len(sample)] = distance.argmin(axis=1)
        return self.names[output[inverse]].reshape(shape)
