"""WorldLab voxel terrain chunk v1: 18×384×18 bytes ordered [y,z,x]."""
import numpy as np

from .core import LIMIT, MAX_Y, MIN_Y, SEA, Grid
from .render import color
from .worldgen.surface import PALETTE, WATER, shade_indices
from .worldgen.terrain import top_solid

CHUNK = 16
HALO = 1
SIDE = CHUNK + 2 * HALO
MIN_CHUNK = (-LIMIT + HALO + CHUNK - 1) // CHUNK
MAX_CHUNK = (LIMIT - CHUNK - HALO) // CHUNK


def format_info():
    return {"format": "worldlab-voxel/1", "size": CHUNK, "halo": HALO,
            "minY": MIN_Y, "maxY": MAX_Y, "sea": SEA, "water": PALETTE.index(WATER),
            "bounds": [MIN_CHUNK, MAX_CHUNK],
            "palette": [{"id": name, "rgb": list(color(name, False))} for name in PALETTE]}


def volume(terrain, cx, cz):
    grid = Grid(cx * CHUNK - HALO, cz * CHUNK - HALO, SIDE, SIDE)
    x, z = (axis.ravel() for axis in grid.points())
    y = np.arange(MIN_Y, MAX_Y + 1)
    solid = terrain.rows(x, y, z) > 0
    top = top_solid(solid, y)
    return shade_indices(y, solid, top, terrain.materials(x, z, top)).tobytes(order="C")
