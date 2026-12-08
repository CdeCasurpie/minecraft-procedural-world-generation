"""Consulta por columna, mapas, cortes de la densidad y etapas didácticas."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

from ..core import AIR, FIELDS, Layer, MAX_Y, MIN_Y, SEA, Status
from ..reference import read_registry
from .biomes import Biomes, sample_fields
from .density import Evaluation, Graph, Node, interpolation
from .noise import Bank, F
from .surface import material, shade

STAGES = ("relief", "density", "material")


def top_solid(solid, ys):
    return np.max(np.where(solid, np.asarray(ys)[:, None], MIN_Y - 1), axis=0).astype(np.int16)


class Terrain:
    def __init__(self, registry, seed, table=None):
        self.seed = seed
        self.bank = Bank(registry["noise"], seed)
        self.graph = Graph(registry["density_function"], self.bank)
        settings = registry["noise_settings"]["minecraft:overworld"]
        # The material layer uses a demonstrative palette, not the material_rule tree.
        router = settings["noise_router"]
        self.nodes = {name: self.graph.compile(router[name]) for name in (*FIELDS, "final_density")}
        self.relief = Node(interpolation(self.graph.compile("minecraft:overworld/sloped_cheese"), 4, 8))
        self.table = table

    def rows(self, xs, ys, zs, stage="density"):
        return self.evaluate(self.relief if stage == "relief" else self.nodes["final_density"], xs, ys, zs)

    def evaluate(self, node, xs, ys, zs):
        xs, zs = np.asarray(xs).ravel(), np.asarray(zs).ravel()
        # Dense rectangles share many lattice corners: use taller batches to
        # avoid rebuilding the same Y-dependent noise at each row boundary.
        # Widely spaced points retain the smaller limit to bound temporary memory.
        area = (int(np.ptp(xs)) + 1) * (int(np.ptp(zs)) + 1) if len(xs) else 0
        batch = 2048 if len(xs) >= 1024 and len(xs) * 2 >= area else 384
        out = np.empty((len(ys), len(xs)), dtype=np.float32)
        for start in range(0, len(xs), batch):
            s = slice(start, start+batch)
            ctx = Evaluation(xs[s], ys, zs[s])
            out[:, s] = ctx.result(node)
        return out

    def climate(self, x, y, z):
        return sample_fields(self.nodes, x, y, z)

    def biomes(self, x, y, z):
        if self.table is None:
            return None
        return self.table.lookup(self.climate(x, y, z))

    def materials(self, xs, zs, top, present=None):
        # Most rows use the same few Y values. Group by quart height, as usual.
        labels = np.empty(len(top), dtype=object)
        labels[:] = ""
        if self.table is not None:
            groups = np.clip(top, MIN_Y, MAX_Y) // 4
            for g in np.unique(groups):
                choose = groups == g
                if present is not None:
                    choose &= present
                if choose.any():
                    labels[choose] = self.biomes(xs[choose], int(g)*4, zs[choose])[0]
        return np.asarray([material(b, y) for b, y in zip(labels, top)], dtype=object)


@lru_cache(maxsize=4)
def _terrain(jar: Path, table: Path, stamp, seed: int):
    registry = read_registry(jar)
    return Terrain(registry, seed, Biomes.load(table) if stamp is not None else None)


def load_terrain(jar, table, seed):
    jar, table = Path(jar).expanduser().resolve(), Path(table).expanduser().resolve()
    s = table.stat() if table.is_file() else None
    return _terrain(jar, table, (s.st_ino, s.st_mtime_ns, s.st_ctime_ns) if s else None, seed)


class Predicted:
    name = "Predicción Python 26.3"

    def __init__(self, terrain, stage="density"):
        if stage not in STAGES:
            raise ValueError("Etapa de generación desconocida")
        self.terrain, self.stage = terrain, stage

    def map(self, grid, layer, y, heightmap):
        xs, zs = (a.ravel() for a in grid.points())
        shape = grid.height, grid.width
        if layer in (*FIELDS, "peaks", "density"):
            if layer == "density":
                result = self.terrain.rows(xs, [y], zs, self.stage)[0]
            else:
                c = self.terrain.climate(xs, y, zs)[0]
                result = (-3 * (np.abs(np.abs(c[:, -1]) - F(2/3)) - F(1/3))
                          if layer == "peaks" else c[:, FIELDS.index(layer)])
            return Layer.present(result.reshape(shape))
        if layer == "biome":
            names = self.terrain.biomes(xs, y, zs)
            if names is None:
                return Layer(np.full(shape, "", dtype=object), np.full(shape, Status.UNAVAILABLE, dtype=np.uint8))
            return Layer.present(names.reshape(shape))
        levels = np.arange(MIN_Y, MAX_Y + 1)
        top = top_solid(self.terrain.rows(xs, levels, zs, self.stage) > 0, levels)
        if layer == "height":
            height = np.maximum(top + 1, SEA) if heightmap == "WORLD_SURFACE" else top + 1
            return Layer.present(height.reshape(shape))
        if heightmap == "WORLD_SURFACE":
            water = top < SEA - 1
        else:
            water = np.zeros(top.shape, dtype=bool)
        if self.stage == "material":
            surface = self.terrain.materials(xs, zs, top, ~water)
        else:
            surface = np.where(top < 0, "minecraft:deepslate", "minecraft:stone")
        return Layer.present(np.where(water, "minecraft:water", np.where(top < MIN_Y, AIR, surface)).reshape(shape))

    def section(self, x, z, axis, width, step, ymin=MIN_Y, ymax=MAX_Y, *, density=False):
        line = np.arange(width) * step
        xs, zs = (x + line, np.full(width, z)) if axis == "x" else (np.full(width, x), z + line)
        levels = np.arange(ymin, ymax + 1)
        if density:
            return Layer.present(self.terrain.rows(xs, levels, zs, self.stage))
        # Use the complete column to distinguish open oceans from enclosed caves
        # even when the user crops the visible Y range.
        ys = np.arange(MIN_Y, MAX_Y + 1)
        solid = self.terrain.rows(xs, ys, zs, self.stage) > 0
        top = top_solid(solid, ys)
        names = self.terrain.materials(xs, zs, top) if self.stage == "material" else None
        blocks = shade(ys, solid, top, names, top_first=self.stage == "material")
        return Layer.present(blocks[ymin-ys[0]:ymax-ys[0]+1])

    def inspect(self, x, y, z, heightmap):
        climate = self.terrain.climate(x, y, z)
        names = self.terrain.biomes(x, y, z)
        ys = np.arange(MIN_Y, MAX_Y + 1)
        rows = self.terrain.rows([x], ys, [z], self.stage)
        solid = rows > 0
        top = top_solid(solid, ys)
        names_top = self.terrain.materials(np.array([x]), np.array([z]), top) if self.stage == "material" else None
        blocks = shade(ys, solid, top, names_top, top_first=self.stage == "material")
        h = int(top[0]) + 1
        return {"status": "PRESENT", "stage": self.stage, "biomeSampling": "quart",
                "height": max(h, SEA) if heightmap == "WORLD_SURFACE" else h,
                "block": blocks[y-MIN_Y, 0], "biome": None if names is None else names[0, 0],
                "density": float(rows[y-MIN_Y, 0]), "climate": dict(zip(FIELDS, map(float, climate[0, 0])))}
