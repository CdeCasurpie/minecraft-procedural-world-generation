"""In-browser adapter for the WorldLab engine. No networking or server in Python."""
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

from .anvil.demo import create_demo
from .core import Grid, LIMIT, MAX_Y, MIN_Y, VERSION
from .reference import read_registry
from .render import png
from .server import choice, integer, selection
from .service import Lab
from .voxels import MAX_CHUNK, MIN_CHUNK, format_info, volume
from .worldgen.biomes import Biomes
from .worldgen.terrain import Predicted, Terrain


class PreviewBiomes:
    """Original illustrative classification of WorldLab's six climate fields."""
    def lookup(self, climate):
        temp, humidity, continents, _, depth, ridges = np.moveaxis(climate, -1, 0)
        names = np.select(
            [depth > .8, continents < -.45, continents < -.22, temp < -.4,
             temp > .35, humidity > .2, ridges > .45],
            ["minecraft:dripstone_caves", "minecraft:deep_ocean", "minecraft:ocean",
             "minecraft:snowy_plains", "minecraft:desert", "minecraft:forest", "minecraft:taiga"],
            default="minecraft:plains",
        )
        return names.astype(object)


class BrowserLab(Lab):
    def __init__(self, jar, climate, snapshot):
        super().__init__(jar, climate, snapshot, x=-17, z=16)
        self.registry = read_registry(jar)
        self.table = Biomes.load(climate) if climate.is_file() else PreviewBiomes()

    @lru_cache(maxsize=2)
    def terrain(self, seed):
        return Terrain(self.registry, seed, self.table)

    def prediction(self, sel):
        return Predicted(self.terrain(sel.seed), sel.stage)

    def info(self):
        return {**super().info(), "seed": "42", "version": VERSION, "climate": True,
                "browser": True, "previewBiomes": isinstance(self.table, PreviewBiomes)}


def open_browser(jar, climate=Path("/worldlab-climate.json")):
    snapshot = Path("/worldlab-demo")
    if not snapshot.exists():
        create_demo(snapshot, radius=2)
    return BrowserLab(Path(jar), climate, snapshot)


def dispatch(lab, path, query):
    """Return MIME and raw bytes using the same queries as the local viewer."""
    args = json.loads(query)
    if path in ("info", "voxel-info", "refresh"):
        return as_json({"info": lab.info, "voxel-info": format_info, "refresh": lab.refresh}[path]())
    sel = selection(args, 42)
    if path == "voxels":
        cx, cz = (integer(args, k, 0, MIN_CHUNK, MAX_CHUNK) for k in ("cx", "cz"))
        return "application/octet-stream", volume(lab.terrain(sel.seed), cx, cz)
    x, z = (integer(args, k, 0, -LIMIT, LIMIT-1) for k in ("x", "z"))
    if path == "point":
        return as_json(lab.inspect(sel, x, z))
    step = integer(args, "step", 1, 1, 64)
    if path == "cut":
        axis = choice(args, "axis", "x", ("x", "z"))
        width = integer(args, "width", 128, 1, 128)
        Grid(x, z, width if axis == "x" else 1, width if axis == "z" else 1, step)
        ymin, ymax = (integer(args, k, default, MIN_Y, MAX_Y)
                      for k, default in (("ymin", MIN_Y), ("ymax", 160)))
        if ymin > ymax:
            raise ValueError("Se requiere ymin ≤ ymax")
        kind = choice(args, "cut", "blocks", ("blocks",) if sel.mode == "observed" else ("blocks", "density"))
        options = {} if sel.mode == "observed" else {"density": kind == "density"}
        section = lab.source(sel).section(x, z, axis, width, step, ymin, ymax, **options)
        return "image/png", png(section, kind, vertical=True)
    if path in ("tile", "metrics"):
        size = integer(args, "size", 16, 1, 32 if path == "metrics" else 16)
        grid = Grid(x, z, size, size, step)
        if path == "metrics":
            return as_json(lab.comparison(sel, grid))
        layer = args.get("layer", "height")
        return "image/png", png(lab.map(sel, grid, layer), layer)
    raise ValueError("Ruta desconocida")


def as_json(document):
    return "application/json", json.dumps(document, ensure_ascii=False, allow_nan=False).encode()
