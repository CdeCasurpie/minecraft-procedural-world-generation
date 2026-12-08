"""Contenedor .mca de Overworld. Nunca abre archivos en modo escritura."""
from __future__ import annotations

import os
import re
import stat
import struct
import zlib
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

from .chunk import Chunk, ChunkError, decode_chunk
from .nbt import MAX_BYTES, InvalidNBT, read_nbt
from ..core import Status

SECTOR = 4096
REGION_NAME = re.compile(r"r\.(-?[0-9]+)\.(-?[0-9]+)\.mca")


def decompress(payload):
    try:
        engine = zlib.decompressobj()
        raw = engine.decompress(payload, MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or engine.unconsumed_tail or engine.unused_data or not engine.eof:
            raise ChunkError("Flujo zlib incompleto, con bytes sobrantes o demasiado grande")
        return raw
    except zlib.error as exc:
        raise ChunkError("Flujo zlib inválido") from exc


def identity(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


@dataclass(frozen=True)
class Region:
    path: Path
    identity: tuple
    table: tuple[int, ...]

    @classmethod
    def open(cls, path):
        with path.open("rb") as f:
            st = os.fstat(f.fileno())
            size = st.st_size
            raw = f.read(2 * SECTOR)
            if not stat.S_ISREG(st.st_mode) or len(raw) != 2 * SECTOR or size % SECTOR:
                raise ChunkError(f"Cabecera o tamaño de región inválido: {path.name}")
            entries = struct.unpack(">1024I", raw[:SECTOR])
            used = {0, 1}
            for entry in entries:
                if not entry:
                    continue
                start, count = entry >> 8, entry & 255
                sectors = range(start, start + count)
                if start < 2 or not count or (start + count) * SECTOR > size or not used.isdisjoint(sectors):
                    raise ChunkError(f"Sectores inválidos o solapados: {path.name}")
                used.update(sectors)
            if identity(st) != identity(os.fstat(f.fileno())):
                raise ChunkError("La región cambió mientras se leía")
        return cls(path, identity(st), entries)

    def read(self, cx, cz):
        entry = self.table[(cz % 32) * 32 + cx % 32]
        if not entry:
            raise ChunkError("Chunk no guardado", Status.MISSING)
        with self.path.open("rb") as f:
            if self.identity != identity(os.fstat(f.fileno())):
                raise ChunkError("La captura cambió en disco: recarga desde una copia estable", Status.UNAVAILABLE)
            f.seek((entry >> 8) * SECTOR)
            raw = f.read((entry & 255) * SECTOR)
            if self.identity != identity(os.fstat(f.fileno())):
                raise ChunkError("La captura cambió durante la lectura", Status.UNAVAILABLE)
        length, = struct.unpack(">I", raw[:4])
        if length < 1 or length + 4 > len(raw):
            raise ChunkError("Longitud de chunk fuera de los sectores asignados")
        codec = raw[4]
        if codec != 2:
            kind = "externo .mcc" if codec & 128 else f"códec {codec}"
            raise ChunkError(f"Compresión no soportada: {kind} (solo zlib)", Status.UNSUPPORTED)
        try:
            return decode_chunk(read_nbt(decompress(raw[5:4 + length])), cx, cz)
        except InvalidNBT as exc:
            raise ChunkError(f"NBT inválido: {exc}") from exc


@dataclass(frozen=True)
class ChunkResult:
    status: Status
    message: str
    chunk: Chunk | None = None


class Snapshot:
    """Una revisión de regiones; al recargar se crea un objeto distinto."""

    def __init__(self, path: Path, revision: int = 1, *, strict=False):
        self.path = path.absolute()
        self.revision = revision
        modern = self.path / "dimensions/minecraft/overworld/region"
        legacy = self.path / "region"
        region = modern if modern.is_dir() else legacy
        if not region.is_dir():
            raise ValueError("No se encontró region/ ni dimensions/minecraft/overworld/region/")
        self.regions = {}
        self.problems = {}
        for item in sorted(region.iterdir()):
            match = REGION_NAME.fullmatch(item.name)
            if not match or item.is_symlink() or not item.is_file():
                continue
            key = tuple(map(int, match.groups()))
            if any(abs(a) > 60000 for a in key) or item.name != f"r.{key[0]}.{key[1]}.mca":
                continue
            try:
                self.regions[key] = Region.open(item)
            except (ChunkError, OSError) as exc:
                self.problems[key] = str(exc)
                if strict:
                    raise ValueError(f"Se conserva la captura anterior: {exc}") from exc
        if not self.regions and (strict or not self.problems):
            raise ValueError("La captura no contiene regiones Anvil utilizables")
        self._cached = OrderedDict()
        self._lock = RLock()

    def info(self):
        return {"revision": self.revision, "regions": len(self.regions), "problems": len(self.problems),
                "captured": max((r.identity[3] for r in self.regions.values()), default=0) / 1e9}

    def center(self):
        candidates = (
            (rx * 32 + i % 32, rz * 32 + i // 32)
            for (rx, rz), region in self.regions.items()
            for i, entry in enumerate(region.table) if entry
        )
        chunk = min(candidates, key=lambda c: c[0] ** 2 + c[1] ** 2, default=(0, 0))
        return chunk[0] * 16 + 8, chunk[1] * 16 + 8

    def get(self, cx, cz):
        with self._lock:
            key = (cx, cz)
            if key in self._cached:
                self._cached.move_to_end(key)
                return self._cached[key]
            result = self._read(cx, cz)
            if result.status not in (Status.UNAVAILABLE, Status.MISSING):
                self._cached[key] = result
                if len(self._cached) > 128:
                    self._cached.popitem(last=False)
            return result

    def _read(self, cx, cz):
        key = cx // 32, cz // 32
        if key in self.problems:
            return ChunkResult(Status.CORRUPT, self.problems[key])
        region = self.regions.get(key)
        if region is None:
            return ChunkResult(Status.MISSING, "Región no guardada")
        try:
            return ChunkResult(Status.PRESENT, "Chunk completo", region.read(cx, cz))
        except ChunkError as exc:
            return ChunkResult(exc.status, str(exc))
        except OSError:
            return ChunkResult(Status.UNAVAILABLE, "No se puede leer la región de la captura")


def validate_update(old: Snapshot, candidate: Snapshot):
    """Verifica todos los chunks de regiones nuevas/modificadas antes de publicar.

    Los chunks con códec/versión no admitidos o incompletos conservan ese estado.
    Un error estructural/IO en una región nueva sí impide publicar.
    """
    changed = set(old.regions) ^ set(candidate.regions)
    for (rx, rz), region in candidate.regions.items():
        previous = old.regions.get((rx, rz))
        if previous and previous.identity == region.identity:
            continue
        changed.add((rx, rz))
        for i, entry in enumerate(region.table):
            if entry:
                result = candidate.get(rx * 32 + i % 32, rz * 32 + i // 32)
                if result.status in (Status.CORRUPT, Status.UNAVAILABLE):
                    raise ValueError(f"Se conserva la captura anterior: {result.message}")
    return changed
