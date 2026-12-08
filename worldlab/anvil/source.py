"""Adaptador de consulta espacial para una revisión de Anvil."""
from __future__ import annotations

import numpy as np

from .region import Snapshot
from ..core import MAX_Y, MIN_Y, Layer, Status, locate


class Observed:
    name = "Captura Minecraft"

    def __init__(self, snapshot: Snapshot):
        self.snapshot = snapshot

    def _load(self, x, z):
        cx, cz, lx, lz = locate(x, z)
        return self.snapshot.get(cx, cz), lx, lz

    def map(self, grid, layer, y, heightmap):
        xs, zs = grid.points()
        categorical = layer in ("surface", "biome")
        values = np.full(xs.shape, "", dtype=object) if categorical else np.zeros(xs.shape, dtype=np.int16)
        status = np.full(xs.shape, Status.MISSING, dtype=np.uint8)
        for i in np.ndindex(values.shape):
            result, lx, lz = self._load(int(xs[i]), int(zs[i]))
            status[i] = result.status
            if result.chunk is None:
                continue
            c = result.chunk
            h = c.height(lx, lz, heightmap)
            value = None
            if layer == "height":
                value = h
            elif layer == "surface" and h is not None and h > MIN_Y:
                value = c.block(lx, h - 1, lz)
            elif layer == "biome":
                value = c.biome(lx, y, lz)
            if value is None:
                status[i] = Status.UNAVAILABLE
            else:
                values[i] = value
        return Layer(values, status)

    def inspect(self, x, y, z, heightmap):
        result, lx, lz = self._load(x, z)
        if result.chunk is None:
            return {"status": result.status.name, "message": result.message}
        c = result.chunk
        return {"status": result.status.name, "message": result.message,
                "height": c.height(lx, lz, heightmap), "block": c.block(lx, y, lz), "biome": c.biome(lx, y, lz),
                "heightmaps": {k: c.height(lx, lz, k) for k in c.heightmaps}, "biomeSampling": "quart"}

    def section(self, x, z, axis, width, step, ymin=MIN_Y, ymax=MAX_Y):
        shape = ymax - ymin + 1, width
        values = np.full(shape, "", dtype=object)
        status = np.full(shape, Status.MISSING, dtype=np.uint8)
        for i in range(width):
            xx = x + i * step if axis == "x" else x
            zz = z + i * step if axis == "z" else z
            result, lx, lz = self._load(xx, zz)
            status[:, i] = result.status
            if result.chunk is None:
                continue
            for y in range(ymin, ymax + 1):
                value = result.chunk.block(lx, y, lz)
                if value is None:
                    status[y - ymin, i] = Status.UNAVAILABLE
                else:
                    values[y - ymin, i] = value
        return Layer(values, status)
