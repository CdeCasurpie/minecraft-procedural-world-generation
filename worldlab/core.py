"""Contratos compartidos: ejes (x, y, z), matrices [z, x] o [y, distancia]."""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
import re

import numpy as np

VERSION = "26.3"
DATA_VERSION = 5023
JAR_SHA1 = "e877b6a07acd633fb3bb475002175cec036e7b87"
MIN_Y, MAX_Y = -64, 319
SEA = 63
LIMIT = 30_000_000
AIR = "minecraft:air"
HEIGHTMAPS = ("WORLD_SURFACE", "OCEAN_FLOOR", "MOTION_BLOCKING", "MOTION_BLOCKING_NO_LEAVES")
FIELDS = ("temperature", "vegetation", "continents", "erosion", "depth", "ridges")


class Status(IntEnum):
    PRESENT = 0
    MISSING = 1
    INCOMPLETE = 2
    UNSUPPORTED = 3
    CORRUPT = 4
    UNAVAILABLE = 5


def seed64(text: str | int) -> int:
    value = str(text).strip()
    if not re.fullmatch(r"[+-]?[0-9]{1,19}", value):
        raise ValueError("La semilla debe ser un entero decimal de 64 bits con signo")
    seed = int(value)
    if not -(1 << 63) <= seed < 1 << 63:
        raise ValueError("Semilla fuera del rango de 64 bits con signo")
    return seed


def locate(x: int, z: int) -> tuple[int, int, int, int]:
    cx, lx = divmod(x, 16)
    cz, lz = divmod(z, 16)
    return cx, cz, lx, lz


@dataclass(frozen=True)
class Grid:
    x: int
    z: int
    width: int
    height: int
    step: int = 1

    def __post_init__(self):
        if not (1 <= self.width <= 128 and 1 <= self.height <= 128 and self.width * self.height <= 16384):
            raise ValueError("Ventana inválida (máximo 128×128 muestras)")
        if self.step not in (1, 2, 4, 8, 16, 32, 64):
            raise ValueError("Paso inválido (potencias de dos entre 1 y 64)")
        if not all(-LIMIT <= i < LIMIT for i in (
                self.x, self.z, self.x + (self.width - 1) * self.step, self.z + (self.height - 1) * self.step)):
            raise ValueError("Coordenadas fuera del mundo")

    def points(self):
        return np.meshgrid(self.x + np.arange(self.width) * self.step,
                           self.z + np.arange(self.height) * self.step)


@dataclass
class Layer:
    values: np.ndarray
    status: np.ndarray

    @classmethod
    def present(cls, values):
        arr = np.asarray(values)
        return cls(arr, np.zeros(arr.shape, dtype=np.uint8))
