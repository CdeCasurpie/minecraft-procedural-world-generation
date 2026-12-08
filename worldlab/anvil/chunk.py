"""Paletas y mapas persistidos de Overworld Java 26.3."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re

import numpy as np

from ..core import AIR, DATA_VERSION, HEIGHTMAPS, MAX_Y, MIN_Y, Status
from .nbt import LongArray

IDENT = re.compile(r"[a-z0-9_.-]+:[a-z0-9_/.-]+")
MASK64 = (1 << 64) - 1


class ChunkError(ValueError):
    def __init__(self, message, status=Status.CORRUPT):
        super().__init__(message)
        self.status = status


def unpack(words, bits: int, count: int) -> np.ndarray:
    """Java guarda ⌊64/bits⌋ valores por long; ninguno atraviesa su borde."""
    per = 64 // bits
    if not isinstance(words, LongArray) or len(words) != (count + per - 1) // per:
        raise ChunkError("LongArray no coincide con el almacenamiento esperado")
    raw = np.array([w & MASK64 for w in words], dtype=np.uint64)
    shift = np.arange(per, dtype=np.uint64) * bits
    return ((raw[:, None] >> shift) & ((1 << bits) - 1)).ravel()[:count].astype(np.uint16)


def identifier(value):
    if not isinstance(value, str) or not IDENT.fullmatch(value):
        raise ChunkError(f"Identificador inválido: {value!r}")
    return value


def block_state(entry):
    if isinstance(entry, str):
        # Java 26.3's BlockState codec writes the identifier alone for the
        # default state, and Name/Properties for a non-default state.
        return identifier(entry)
    if not isinstance(entry, dict):
        raise ChunkError("Estado de bloque no es identificador ni compound")
    name = identifier(entry.get("Name"))
    props = entry.get("Properties", {})
    if not isinstance(props, dict) or any(
        not re.fullmatch(r"[a-z0-9_]+", k) or not isinstance(v, str)
        or not re.fullmatch(r"[a-z0-9_.-]+", v) for k, v in props.items()
    ):
        raise ChunkError("Propiedades de bloque inválidas")
    return name + ("[" + ",".join(f"{k}={props[k]}" for k in sorted(props)) + "]" if props else "")


@dataclass
class Palette:
    names: tuple[str, ...]
    indices: np.ndarray | None

    def get(self, i):
        return self.names[0 if self.indices is None else int(self.indices[i])]


def palette(obj, count, parse, minimum_bits):
    if not isinstance(obj, dict) or not isinstance(obj.get("palette"), list):
        raise ChunkError("Paleta ausente o inválida")
    entries = obj["palette"]
    if not 1 <= len(entries) <= count:
        raise ChunkError("Tamaño de paleta inválido")
    names = tuple(map(parse, entries))
    if len(names) == 1 and "data" not in obj:
        return Palette(names, None)
    indices = unpack(obj.get("data"), max(minimum_bits, (len(names) - 1).bit_length()), count)
    if indices.max() >= len(names):
        raise ChunkError("Índice fuera de paleta")
    return Palette(names, indices)


@dataclass
class Chunk:
    cx: int
    cz: int
    sections: dict[int, tuple[Palette, Palette]]
    heightmaps: dict[str, np.ndarray]

    def height(self, lx, lz, kind):
        values = self.heightmaps.get(kind)
        return None if values is None else int(values[lz * 16 + lx])

    def block(self, lx, y, lz):
        section = self.sections.get(y // 16)
        if not MIN_Y <= y <= MAX_Y:
            return None
        # Entire absent sections are not asserted to be observed air.
        return None if section is None else section[0].get((y % 16) * 256 + lz * 16 + lx)

    def biome(self, lx, y, lz):
        section = self.sections.get(y // 16)
        return None if section is None else section[1].get((y % 16 // 4) * 16 + (lz // 4) * 4 + lx // 4)


def decode_chunk(raw, cx, cz):
    if raw.get("DataVersion") != DATA_VERSION:
        raise ChunkError(f"DataVersion {raw.get('DataVersion')!r}; se requiere {DATA_VERSION}", Status.UNSUPPORTED)
    if (raw.get("xPos"), raw.get("zPos")) != (cx, cz):
        raise ChunkError("Coordenadas NBT y cabecera Anvil no coinciden")
    if raw.get("Status") not in ("minecraft:full", "full"):
        raise ChunkError(f"Chunk aún no completo: {raw.get('Status')!r}", Status.INCOMPLETE)
    if raw.get("yPos", MIN_Y // 16) != MIN_Y // 16:
        raise ChunkError("Altura de dimensión no soportada", Status.UNSUPPORTED)
    heightmaps = raw.get("Heightmaps", {})
    if not isinstance(heightmaps, dict):
        raise ChunkError("Heightmaps no es un compound")
    heights = {}
    for kind in HEIGHTMAPS:
        if kind in heightmaps:
            values = unpack(heightmaps[kind], 9, 256)
            if values.max() > MAX_Y + 1 - MIN_Y:
                raise ChunkError(f"{kind}: altura fuera de rango")
            heights[kind] = values.astype(np.int16) + MIN_Y
    sections = {}
    seen = set()
    section_entries = raw.get("sections", [])
    if not isinstance(section_entries, list) or len(section_entries) > 32:
        raise ChunkError("Lista de secciones inválida")
    for section in section_entries:
        if not isinstance(section, dict) or not isinstance(sy := section.get("Y"), int):
            raise ChunkError("Sección sin coordenada Y")
        if sy in seen:
            raise ChunkError("Sección duplicada")
        seen.add(sy)
        if not MIN_Y // 16 <= sy <= MAX_Y // 16:
            if {"block_states", "biomes"} & section.keys():
                raise ChunkError("Sección de terreno fuera de Overworld", Status.UNSUPPORTED)
            continue  # luz en las secciones limítrofes
        if not ({"block_states", "biomes"} & section.keys()):
            continue
        # ChunkSerializer defaults a missing block_states container to uniform air.
        blocks = (palette(section["block_states"], 4096, block_state, 4) if "block_states" in section
                  else Palette((AIR,), None))
        if "biomes" not in section:
            raise ChunkError("Sección de terreno sin biomas", Status.INCOMPLETE)
        sections[sy] = blocks, palette(section["biomes"], 64, identifier, 1)
    return Chunk(cx, cz, sections, heights)


def decoded_hash(chunk):
    """Contrato de verificación independiente (Java/Python), no hash de NBT."""
    check = sha256()

    def emit(value):
        check.update(str(value).encode("utf-8") + b"\n")

    for kind in HEIGHTMAPS:
        for i in chunk.heightmaps[kind]:
            emit(i)
    for section in range(MIN_Y // 16, MAX_Y // 16 + 1):
        blocks, biomes = chunk.sections[section]
        for i in range(4096):
            emit(blocks.get(i))
        for i in range(64):
            emit(biomes.get(i))
    return check.hexdigest()
