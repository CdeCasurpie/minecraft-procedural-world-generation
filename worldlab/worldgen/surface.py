"""Paleta didáctica separada del fill. No simula MaterialSystem de vanilla."""
from __future__ import annotations

import numpy as np

from ..core import AIR, MIN_Y, SEA

STONE, DEEPSLATE = "minecraft:stone", "minecraft:deepslate"
WATER = "minecraft:water"


def material(biome, y):
    short = (biome or "").removeprefix("minecraft:")
    if "badlands" in short:
        return "minecraft:terracotta"
    if short in ("desert", "beach", "snowy_beach") or "ocean" in short and y >= 52:
        return "minecraft:sand"
    if "frozen" in short or y >= 125:
        return "minecraft:snow_block"
    if y < SEA - 1:
        return "minecraft:gravel"
    return "minecraft:grass_block"


def shade(ys, solid, tops, names=None, *, top_first=True):
    """Return pedagogical materials without placing features or simulating fluids."""
    y = np.asarray(ys)[:, None]
    ocean = (y < SEA) & (y > tops[None, :])
    m = np.where(solid, np.where(y < 0, DEEPSLATE, STONE), np.where(ocean, WATER, AIR)).astype(object)
    if top_first:
        where = solid & (y == tops[None, :]) & (y > MIN_Y)
        m = np.where(where, np.asarray(names, dtype=object)[None, :], m)
        m = np.where(solid & (y == MIN_Y), "minecraft:bedrock", m)
    return m
