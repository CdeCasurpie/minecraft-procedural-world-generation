"""Gradientes, interpolación de Perlin, octavas normales y relieve legado."""
from __future__ import annotations

import math
import numpy as np

from .rng import Random

F = np.float32
GRADIENTS = np.array([
    [1, 1, 0], [-1, 1, 0], [1, -1, 0], [-1, -1, 0],
    [1, 0, 1], [-1, 0, 1], [1, 0, -1], [-1, 0, -1],
    [0, 1, 1], [0, -1, 1], [0, 1, -1], [0, -1, -1],
    [1, 1, 0], [0, -1, 1], [-1, 1, 0], [0, -1, -1],
], dtype=np.float32)


def lerp(t, a, b):
    return a + t * (b - a)


def fade(t):
    return t * t * t * (t * (t * F(6) - F(15)) + F(10))


def _coordinates(v, offset):
    v = np.asarray(v, dtype=np.float64)
    # Keep only the low part of very large coordinates, before adding the offset.
    v = v - np.floor(v / 33554432.0 + 0.5) * 33554432.0 + offset
    cell = np.floor(v)
    return cell.astype(np.int64) & 255, v - cell


class Perlin:
    def __init__(self, rng, smear=0.0):
        self.offset = tuple(rng.double() * 256 for _ in range(3))
        row = list(range(256))
        for i in range(256):
            j = i + rng.bounded(256 - i)
            row[i], row[j] = row[j], row[i]
        self.p = np.array(row, dtype=np.uint16)
        self.smear = smear

    def sample(self, x, y, z):
        px, dx = _coordinates(x, self.offset[0])
        py, dy = _coordinates(y, self.offset[1])
        pz, dz = _coordinates(z, self.offset[2])
        yf = F(dy)
        if self.smear:
            base = np.where((y >= 0) & (y < dy), y, dy)
            dy = dy - np.floor(base / self.smear + float(F(1e-7))) * self.smear
        dx, dy, dz = F(dx), F(dy), F(dz)
        p = self.p

        def dot(i, j, k):
            h = p[(p[(p[(px + i) & 255] + py + j) & 255] + pz + k) & 255] & 15
            return (GRADIENTS[h, 0] * (dx - F(i)) + GRADIENTS[h, 1] * (dy - F(j))
                    + GRADIENTS[h, 2] * (dz - F(k)))

        t, u, v = fade(dx), fade(yf), fade(dz)
        lower = lerp(u, lerp(t, dot(0, 0, 0), dot(1, 0, 0)), lerp(t, dot(0, 1, 0), dot(1, 1, 0)))
        upper = lerp(u, lerp(t, dot(0, 0, 1), dot(1, 0, 1)), lerp(t, dot(0, 1, 1), dot(1, 1, 1)))
        return lerp(v, lower, upper)


class Stack:
    def __init__(self, layers):
        self.layers = tuple(layers)

    def sample(self, x, y, z):
        total = F(0)
        for noise, freq, weight in self.layers:
            total = total + weight * noise.sample(x * freq, y * freq, z * freq)
        return total


def normal(rng, settings):
    first, second = rng.positional(), rng.positional()
    count, start = settings.get("octave_count", 1), settings["base_octave"]
    base = settings.get("base_amplitude", 1.)
    normalization = settings.get("normalize", "enabled")
    modifiers = settings.get("amplitude_modifiers") or [1] * count
    amps = [base * a * 0.5**i for i, a in enumerate(modifiers)]
    if normalization != "disabled":
        factor = 0.5**(1 - count) / (0.5**-count - 1.0)
        amps = [a * factor for a in amps]
    active = [i for i, a in enumerate(amps) if a]
    if not active:
        return Stack(())
    # Most 26.3 parameters are encoded using the default normalization.
    if normalization == "legacy":
        span = active[-1] - active[0] + 1
        scale = (1 / 6) / (0.1 * (1 + 1 / span)) / base
    else:
        # The codec only disables geometric amplitude normalization; the
        # stored stack's deviation normalization is still applied.
        sigma = math.sqrt(2 * sum((abs(a) * 0.2702247831245211)**2 for a in amps))
        scale = math.fsum(abs(a) for a in amps) / 3 / sigma
    layers = []
    for i in active:
        label = f"octave_{start + i}"
        frequency = 2.0**(start + i)
        layers.extend(((Perlin(first.named(label)), frequency, F(amps[i] * scale)),
                       (Perlin(second.named(label)), frequency * 1.0181268882175227, F(amps[i] * scale))))
    return Stack(layers)


class Blended:
    def __init__(self, rng, settings):
        self.x_scale = 684.412 * settings["xz_scale"]
        self.y_scale = 684.412 * settings["y_scale"]
        self.x_factor, self.y_factor = settings["xz_factor"], settings["y_factor"]
        s = self.y_scale * settings.get("smear_scale_multiplier", 8)

        def stack(n, smear, amp):
            return Stack((Perlin(rng, smear * 0.5**i), 0.5**i, F(amp / (2**n - 1) * 2**i))
                         for i in range(n))

        self.left = stack(16, s, 1 - 2**-16)
        self.right = stack(16, s, 1 - 2**-16)
        self.main = stack(8, s / self.y_factor, 12.75)

    def sample(self, x, y, z):
        a = self.left.sample(x * self.x_scale, y * self.y_scale, z * self.x_scale)
        b = self.right.sample(x * self.x_scale, y * self.y_scale, z * self.x_scale)
        sx, sy = self.x_scale / self.x_factor, self.y_scale / self.y_factor
        t = np.clip(self.main.sample(x * sx, y * sy, z * sx) + F(.5), F(0), F(1))
        return lerp(t, a, b)


class Bank:
    def __init__(self, registry, seed):
        self.registry = registry
        self.random = Random.from_seed(seed).positional()
        self.cache = {}

    def get(self, name):
        if name not in self.cache:
            self.cache[name] = normal(self.random.named(name), self.registry[name])
        return self.cache[name]
