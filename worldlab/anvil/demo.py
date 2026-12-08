"""Un mundo de prueba sintético, independiente del lector y del generador."""
from __future__ import annotations

from collections import defaultdict
import math
import struct
import zlib
from pathlib import Path

from ..core import DATA_VERSION, HEIGHTMAPS, MIN_Y


def _tag(kind, payload):
    return kind, payload


def _text(s):
    raw = s.encode("utf-8")
    return struct.pack(">H", len(raw)) + raw


def _payload(kind, value):
    if kind in (1, 3):
        return struct.pack(">b" if kind == 1 else ">i", value)
    if kind == 8:
        return _text(value)
    if kind == 9:
        t, rows = value
        return bytes((t,)) + struct.pack(">i", len(rows)) + b"".join(_payload(t, obj) for obj in rows)
    if kind == 10:
        return b"".join(bytes((t,)) + _text(k) + _payload(t, v) for k, (t, v) in value.items()) + b"\0"
    if kind == 12:
        return struct.pack(">i", len(value)) + b"".join(struct.pack(">Q", w) for w in value)
    raise ValueError(kind)


def pack_words(values, bits):
    result = [0] * math.ceil(len(values) / (64 // bits))
    for i, v in enumerate(values):
        j, slot = divmod(i, 64 // bits)
        result[j] |= int(v) << (bits * slot)
    return result


def _palette(ids, *, biome):
    names = list(dict.fromkeys(ids))
    index = {v: i for i, v in enumerate(names)}
    if biome:
        listing = 8, names
    else:
        def block(v):
            name, sep, props = v.partition("[")
            out = {"Name": _tag(8, name)}
            if sep:
                out["Properties"] = _tag(10, {a: _tag(8, b) for a, b in
                                              (f.split("=") for f in props[:-1].split(","))})
            return out
        listing = 10, [block(v) for v in names]
    out = {"palette": _tag(9, listing)}
    if len(names) > 1:
        bits = max((len(names)-1).bit_length(), 1 if biome else 4)
        out["data"] = _tag(12, pack_words([index[v] for v in ids], bits))
    return out


def demo_chunk(cx, cz, *, edited=False):
    xyz = [(cx*16 + x, cz*16 + z) for z in range(16) for x in range(16)]
    ground = [int(61 + 16 * math.sin((x+11) / 40) + 12 * math.cos((z-9) / 33)
                  + 4 * math.sin((x-z)/12)) for x, z in xyz]

    def block(i, y):
        x, z = xyz[i]
        h = ground[i]
        short = "air"
        if edited and x == -1 and z == -1 and max(h + 1, 63) <= y <= max(h + 4, 66):
            short = "gold_block"
        elif y == MIN_Y:
            short = "bedrock"
        elif y > h:
            if y < 63:
                short = "water[level=0]"
        elif -20 + 5*math.sin(x/17) < y < -12 + 5*math.sin(x/17) and math.cos(z/11) > -0.2:
            short = "cave_air"
        elif y == h:
            short = "sand" if h < 63 else "grass_block[snowy=false]"
        elif y > h - 4:
            short = "dirt"
        else:
            short = "deepslate[axis=y]" if y < 0 else "stone"
        return "minecraft:" + short

    surface = [max(g + 1, 63) for g in ground]
    solid = [g + 1 for g in ground]
    if edited and (cx, cz) == (-1, -1):
        surface[-1] = solid[-1] = max(ground[-1] + 5, 67)
    sections = []
    for sy in range(-4, 20):
        blocks = [block(i, y) for y in range(sy*16, sy*16 + 16) for i in range(256)]
        biomes = ["minecraft:" + ("deep_dark" if sy < -1 else "ocean" if ground[z*16+x] < 62
                                  else "forest" if ground[z*16+x] > 73 else "plains")
                  for _ in range(4) for z in range(0, 16, 4) for x in range(0, 16, 4)]
        sections.append({"Y": _tag(1, sy), "block_states": _tag(10, _palette(blocks, biome=False)),
                         "biomes": _tag(10, _palette(biomes, biome=True))})
    root = {"DataVersion": _tag(3, DATA_VERSION), "xPos": _tag(3, cx), "zPos": _tag(3, cz),
            "yPos": _tag(3, -4), "Status": _tag(8, "minecraft:full"), "sections": _tag(9, (10, sections)),
            "Heightmaps": _tag(10, {k: _tag(12, pack_words([h - MIN_Y for h in
                                                             (solid if k == "OCEAN_FLOOR" else surface)], 9))
                                     for k in HEIGHTMAPS})}
    return b"\x0a\x00\x00" + _payload(10, root)


def region_bytes(chunks):
    table = [0] * 1024
    data = bytearray()
    for (cx, cz), raw in sorted(chunks.items()):
        zipped = zlib.compress(raw)
        frame = struct.pack(">IB", 1 + len(zipped), 2) + zipped
        sectors = math.ceil(len(frame) / 4096)
        table[(cz % 32)*32 + cx % 32] = ((2 + len(data)//4096) << 8) | sectors
        data.extend(frame.ljust(sectors * 4096, b"\0"))
    return struct.pack(">1024I", *table) + bytes(4096) + data


def create_demo(output: Path, radius=3, *, edited=False):
    root = output.expanduser().absolute()
    if not 1 <= radius <= 6:
        raise ValueError("Radio demo entre 1 y 6 chunks")
    root.mkdir(parents=True, exist_ok=False)  # never overwrites a save
    region = root / "dimensions/minecraft/overworld/region"
    region.mkdir(parents=True)
    groups = defaultdict(dict)
    for cz in range(-radius, radius):
        for cx in range(-radius, radius):
            groups[cx//32, cz//32][cx, cz] = demo_chunk(cx, cz, edited=edited)
    for (rx, rz), chunks in groups.items():
        (region / f"r.{rx}.{rz}.mca").write_bytes(region_bytes(chunks))
    (root / "DEMO.txt").write_text("Captura sintética WorldLab; no es un save jugable ni una salida vanilla.\n",
                                   encoding="utf-8")
