"""Paleta didáctica separada del fill. No simula MaterialSystem de vanilla."""
from __future__ import annotations

import numpy as np

from ..core import AIR, MIN_Y, SEA

STONE, DEEPSLATE = "minecraft:stone", "minecraft:deepslate"
WATER = "minecraft:water"
BEDROCK, TERRACOTTA, SAND, SNOW, GRAVEL, GRASS = (
    f"minecraft:{name}" for name in ("bedrock", "terracotta", "sand", "snow_block", "gravel", "grass_block")
)
PALETTE = (AIR, STONE, DEEPSLATE, WATER, BEDROCK, TERRACOTTA, SAND, SNOW, GRAVEL, GRASS)
INDEX = {name: i for i, name in enumerate(PALETTE)}


def material(biome, y):
    short = (biome or "").removeprefix("minecraft:")
    if "badlands" in short:
        return TERRACOTTA
    if short in ("desert", "beach", "snowy_beach") or "ocean" in short and y >= 52:
        return SAND
    if "frozen" in short or y >= 125:
        return SNOW
    if y < SEA - 1:
        return GRAVEL
    return GRASS


def shade_indices(ys, solid, tops, names=None, *, top_first=True):
    """Shared palette for the cut, inspector and playable 3D volume."""
    y = np.asarray(ys)[:, None]
    ocean = (y < SEA) & (y > tops[None, :])
    m = np.where(solid, np.where(y < 0, INDEX[DEEPSLATE], INDEX[STONE]), np.where(ocean, INDEX[WATER], 0))
    if top_first:
        where = solid & (y == tops[None, :]) & (y > MIN_Y)
        m = np.where(where, np.asarray([INDEX[n] for n in names])[None, :], m)
        m = np.where(solid & (y == MIN_Y), INDEX[BEDROCK], m)
    return m.astype(np.uint8)


def shade(ys, solid, tops, names=None, *, top_first=True):
    return np.asarray(PALETTE, dtype=object)[shade_indices(ys, solid, tops, names, top_first=top_first)]
