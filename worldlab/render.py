"""Renders reproducibles: colores propios, nunca texturas copiadas del juego."""
from functools import lru_cache
from hashlib import blake2s
from io import BytesIO

import numpy as np
from PIL import Image

from .core import MAX_Y, MIN_Y, SEA, Status

BLOCK = {"air": "#142032", "cave_air": "#142032", "void_air": "#142032", "stone": "#84949e",
         "deepslate": "#414758", "bedrock": "#24222c", "water": "#2475ab", "lava": "#f4753c",
         "grass_block": "#83ad66", "dirt": "#8c6147", "sand": "#e9c483", "gravel": "#a1978e",
         "snow_block": "#dfedf2", "terracotta": "#c47959", "gold_block": "#edb64c"}
BIOME = {"plains": "#bacb7c", "forest": "#629960", "dark_forest": "#3c785c", "ocean": "#3169a5",
         "deep_ocean": "#1e427c", "deep_dark": "#314355", "desert": "#e8ba75", "river": "#488dac",
         "snowy_plains": "#b6d5dc", "beach": "#d5c88a", "taiga": "#6eaaa3", "jungle": "#579b45",
         "badlands": "#ce8462", "lush_caves": "#9dc769", "dripstone_caves": "#ab8e7d"}
MISSING = {Status.MISSING: (27, 38, 50), Status.INCOMPLETE: (136, 101, 52),
           Status.UNSUPPORTED: (130, 64, 136), Status.CORRUPT: (200, 66, 88),
           Status.UNAVAILABLE: (82, 82, 104)}


@lru_cache(maxsize=4096)
def color(name, biome):
    key = name.split("[", 1)[0].split(":", 1)[-1]
    if hex_color := (BIOME if biome else BLOCK).get(key):
        return tuple(bytes.fromhex(hex_color[1:]))
    code = blake2s(key.encode("utf-8"), digest_size=3).digest()
    return tuple(55 + int(v * .64) for v in code)


def colors(layer, kind):
    arr = layer.values
    missing = layer.status != Status.PRESENT
    if kind in ("surface", "biome", "blocks"):
        rgb = np.zeros((*arr.shape, 3), dtype=np.uint8)
        for ident in np.unique(arr[~missing]):
            rgb[arr == ident] = color(str(ident), kind == "biome")
    else:
        if kind == "delta":
            span, base, low, high = 24, (233, 224, 206), (36, 107, 200), (205, 52, 61)
            v = arr.astype(float) / span
        elif kind == "height":
            stops = (MIN_Y, 32, SEA-1, SEA, 90, 128, 192, MAX_Y)
            shades = ((22, 50, 82), (43, 98, 145), (129, 181, 201), (62, 113, 82),
                      (140, 175, 105), (217, 194, 131), (164, 129, 99), (249, 245, 231))
        else:
            v = arr.astype(float) * 1.7
            base, low, high = (234, 221, 191), (36, 62, 132), (209, 87, 51)
        if kind == "height":
            rgb = np.rint(np.stack([np.interp(arr, stops, channel) for channel in zip(*shades)], axis=-1)).astype(np.uint8)
        else:
            low, base, high = map(np.array, (low, base, high))
            f = np.clip(np.abs(v), 0, 1)[..., None]
            rgb = np.rint(base + f * (np.where(v[..., None] >= 0, high, low) - base)).astype(np.uint8)
    yy, xx = np.indices(arr.shape)
    for status, tint in MISSING.items():
        mask = layer.status == status
        rgb[mask] = tint
        rgb[mask & ((xx+yy) % 7 < 2)] = np.minimum(255, np.array(tint) + 18)
    return rgb


def png(layer, kind, *, vertical=False, scale=1):
    rgb = colors(layer, kind)
    image = Image.fromarray(rgb[::-1] if vertical else rgb)
    if scale != 1:
        image = image.resize((image.width * scale, image.height * scale), Image.Resampling.NEAREST)
    buf = BytesIO()
    image.save(buf, format="PNG", compress_level=3)
    return buf.getvalue()
