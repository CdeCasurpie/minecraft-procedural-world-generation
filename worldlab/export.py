"""Paletas y RLE para un consumidor neutro (p. ej., Roblox/Luau)."""
from __future__ import annotations

from itertools import groupby
import numpy as np

from .core import VERSION


def tileset(selection, grid, kind, layer):
    flat = layer.values.ravel()
    status = layer.status.ravel()
    categorical = kind in ("surface", "biome")
    palette = sorted(set(map(str, flat[status == 0]))) if categorical else None
    indices = {v: i for i, v in enumerate(palette or [])}
    run = []
    cells = ((int(s), None if s else indices[str(v)] if categorical else int(v)) for s, v in zip(status, flat))
    for key, values in groupby(cells):
        run.append([sum(1 for _ in values), *key])
    return {"format": "worldlab-tile/1", "version": VERSION, "dimension": "minecraft:overworld",
            "origin": [grid.x, grid.z], "size": [grid.width, grid.height], "step": grid.step,
            "axis_order": "row-major z,x; x fastest", "layer": kind, "source": selection.mode,
            "seed": None if selection.mode == "observed" else str(selection.seed), "stage": selection.stage,
            "y": selection.y, "heightmap": selection.heightmap if kind != "biome" else None,
            "height_semantics": "first_available_y_above_top" if kind == "height" else None,
            "integer_domain": "signed", "palette": palette, "runs": run}
