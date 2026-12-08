"""Evaluador vectorial del grafo vanilla de densidad de un mundo nuevo.

x,z son columnas (1,N); y son niveles (M,1). Se reutilizan las esquinas
de las celdas sin reemplazar la evaluación discreta a nivel de bloque.
"""
from __future__ import annotations

import operator
import numpy as np

from .noise import Blended, F, lerp

BINARY = {"add": operator.add, "sub": operator.sub, "mul": operator.mul, "div": operator.truediv,
          "min": np.minimum, "max": np.maximum}


def _cube(x):
    return x * x * x


def _squeeze(x):
    v = np.clip(x, F(-1), F(1))
    return v / F(2) - _cube(v) / F(24)


UNARY = {"abs": np.abs, "square": np.square, "cube": _cube, "negate": operator.neg,
         "squeeze": _squeeze, "half_negative": lambda v: np.where(v < 0, v * F(.5), v),
         "quarter_negative": lambda v: np.where(v < 0, v * F(.25), v)}


class Evaluation:
    def __init__(self, x, y, z):
        self.x, self.z = np.atleast_1d(x).astype(np.int64).reshape(1, -1), np.atleast_1d(z).astype(np.int64).reshape(1, -1)
        self.y = np.atleast_1d(y).astype(np.int64).reshape(-1, 1)
        if self.x.shape != self.z.shape:
            raise ValueError("Cada x debe tener un z")
        self.shape = (self.y.size, self.x.size)
        self.values = {}
        self.children = {}

    def result(self, node):
        return np.broadcast_to(node(self), self.shape)

    def sliced(self, axis, coordinate):
        key = axis, coordinate
        if key not in self.children:
            positions = {a: getattr(self, a) for a in "xyz"}
            positions[axis] = np.full_like(positions[axis], coordinate)
            if axis == "y":
                positions["y"] = [coordinate]  # broadcasting reuses this whole plane
            self.children[key] = Evaluation(**positions)
        return self.children[key]

    def lattice(self, h, v):
        key = "lattice", h, v
        if key not in self.children:
            x0, z0 = (self.x.ravel() // h) * h, (self.z.ravel() // h) * h
            y0 = self.y.ravel() // v * v
            rows = np.concatenate([np.column_stack((x0 + dx, z0 + dz))
                                   for dz in (0, h) for dx in (0, h)])
            horizontal, indices = np.unique(rows, axis=0, return_inverse=True)
            ys, yi = np.unique(np.concatenate((y0, y0 + v)), return_inverse=True)
            self.children[key] = (
                Evaluation(horizontal[:, 0], ys, horizontal[:, 1]),
                indices.reshape(4, -1), yi.reshape(2, -1),
                F(self.x % h) / F(h), F(self.y % v) / F(v), F(self.z % h) / F(h),
            )
        return self.children[key]


class Node:
    def __init__(self, fn, cached=False):
        self.fn = fn
        self.cached = cached

    def __call__(self, ctx):
        if not self.cached:
            return self.fn(ctx)
        if self not in ctx.values:
            ctx.values[self] = self.fn(ctx)
        return ctx.values[self]


def interpolation(node, horizontal, vertical):
    def evaluate(ctx):
        cell, (xz0, xz1, xz2, xz3), (y0, y1), tx, ty, tz = ctx.lattice(horizontal, vertical)
        values = cell.result(node)

        def layer(i):
            return values[i[0][:, None], i[1][None, :]]

        a = lerp(ty, lerp(tx, layer((y0, xz0)), layer((y0, xz1))),
                 lerp(tx, layer((y1, xz0)), layer((y1, xz1))))
        b = lerp(ty, lerp(tx, layer((y0, xz2)), layer((y0, xz3))),
                 lerp(tx, layer((y1, xz2)), layer((y1, xz3))))
        return lerp(tz, a, b)
    return evaluate


def spline(spec, compile_node):
    if isinstance(spec, (int, float)):
        return Node(lambda _: F(spec))
    coord = compile_node(spec["coordinate"])
    points = spec["points"]
    knots = np.array([p["location"] for p in points], dtype=np.float32)
    slopes = np.array([p["derivative"] for p in points], dtype=np.float32)
    values = tuple(spline(p["value"], compile_node) for p in points)

    def sample(ctx):
        x = coord(ctx)
        pos = np.searchsorted(knots, x, side="right") - 1
        result = F(0)
        for i in np.unique(pos):
            if i < 0:
                v = values[0](ctx) + slopes[0] * (x - knots[0])
            elif i == len(knots) - 1:
                v = values[i](ctx) + slopes[i] * (x - knots[i])
            else:
                width = knots[i+1] - knots[i]
                t = (x - knots[i]) / width
                a, b = values[i](ctx), values[i+1](ctx)
                v = lerp(t, a, b) + t * (F(1)-t) * lerp(t, slopes[i]*width - (b-a), -slopes[i+1]*width + (b-a))
            result = np.where(pos == i, v, result)
        return result

    return Node(sample)


class Graph:
    def __init__(self, registry, bank):
        self.registry = registry
        self.bank = bank
        self.references = {}
        self.blends = {}

    def compile(self, cfg):
        if isinstance(cfg, (int, float)):
            return Node(lambda _: F(cfg))
        if isinstance(cfg, str):
            if cfg not in self.references:
                result = self.compile(self.registry[cfg])
                result.cached = True
                self.references[cfg] = result
            return self.references[cfg]
        kind = cfg["type"].removeprefix("minecraft:")
        c = self.compile
        if kind in BINARY:
            a, b, op = c(cfg["left"]), c(cfg["right"]), BINARY[kind]
            return Node(lambda ctx: op(a(ctx), b(ctx)))
        if kind in UNARY:
            a, op = c(cfg["input"]), UNARY[kind]
            return Node(lambda ctx: op(a(ctx)))
        if kind == "clamp":
            a, lo, hi = c(cfg["input"]), F(cfg["min"]), F(cfg["max"])
            return Node(lambda ctx: np.clip(a(ctx), lo, hi))
        if kind == "gradient":
            axis = cfg["axis"]
            start, end = F(cfg["from_coordinate"]), F(cfg["to_coordinate"])
            a, b = F(cfg["from_value"]), F(cfg["to_value"])
            return Node(lambda ctx: lerp(np.clip((F(getattr(ctx, axis))-start)/(end-start), F(0), F(1)), a, b))
        if kind == "range_choice":
            a, b, d = map(c, (cfg["input"], cfg["when_in_range"], cfg["when_out_of_range"]))
            lo, hi = F(cfg["min_inclusive"]), F(cfg["max_exclusive"])

            def choose(ctx):
                value = a(ctx)
                select = (value >= lo) & (value < hi)
                if np.all(select):
                    return b(ctx)
                if not np.any(select):
                    return d(ctx)
                return np.where(select, b(ctx), d(ctx))
            return Node(choose)
        if kind == "interval_select":
            a = c(cfg["input"])
            steps = np.array(cfg["thresholds"], dtype=np.float32)
            functions = [c(f) for f in cfg["functions"]]

            def choose(ctx):
                selector = np.searchsorted(steps, a(ctx), side="right")
                out = F(0)
                for i in np.unique(selector):
                    out = np.where(selector == i, functions[i](ctx), out)
                return out
            return Node(choose)
        if kind == "noise":
            n = self.bank.get(cfg["noise"])
            h, v = cfg["xz_scale"], cfg["y_scale"]
            sx, sz = c(cfg.get("shift_x", 0)), c(cfg.get("shift_z", 0))
            return Node(lambda p: n.sample(p.x*h + sx(p), p.y*v if v else 0., p.z*h + sz(p)))
        if kind in ("shift_a", "shift_b"):
            n = self.bank.get(cfg["noise"])
            if kind == "shift_a":
                return Node(lambda p: F(4) * n.sample(p.x*.25, 0., p.z*.25))
            return Node(lambda p: F(4) * n.sample(p.z*.25, p.x*.25, 0.))
        if kind == "old_blended_noise":
            key = tuple(sorted(cfg.items()))
            if key not in self.blends:
                self.blends[key] = Blended(self.bank.random.named("minecraft:terrain"), cfg)
            n = self.blends[key]
            return Node(lambda p: n.sample(p.x, p.y, p.z))
        if kind == "spline":
            return spline(cfg["spline"], c)
        if kind == "lerp":
            t, a, b = c(cfg["alpha"]), c(cfg["first"]), c(cfg["second"])
            return Node(lambda ctx: lerp(t(ctx), a(ctx), b(ctx)))
        if kind == "slice":
            a, axis, coordinate = c(cfg["input"]), cfg["axis"], cfg["coordinate"]
            return Node(lambda p: a(p.sliced(axis, coordinate)))
        if kind == "cache":
            return Node(c(cfg["input"]), cached=True)
        if kind == "interpolated":
            return Node(interpolation(c(cfg["input"]), cfg["cell_size_xz"], cfg["cell_size_y"]), cached=True)
        if kind == "find_top_surface":
            upper, density = c(cfg["upper_bound"]), c(cfg["density"])
            lower, step = cfg["lower_bound"], cfg["cell_height"]

            def top(ctx):
                # This vanilla node probes a column from its own upper bound.
                hi = np.broadcast_to(upper(ctx.sliced("y", 0)), (1, ctx.x.size)).astype(np.int64)
                hi = hi // step * step
                levels = np.arange(lower, max(lower, int(hi.max())) + 1, step)
                probe = Evaluation(ctx.x, levels, ctx.z)
                solid = (probe.result(density) > 0) & (probe.y <= hi)
                return np.max(np.where(solid, probe.y, lower), axis=0, keepdims=True).astype(np.float32)
            return Node(top, cached=True)
        if kind == "blend_density":
            return c(cfg["input"])  # no neighboring old chunks in this source
        if kind in ("blend_alpha", "blend_offset", "beardifier"):
            return c(1 if kind == "blend_alpha" else 0)
        if kind == "distance_to_point":
            if cfg["metric"] not in ("euclidean", "euclidean_squared", "manhattan", "chebyshev"):
                raise ValueError(f"Métrica no soportada: {cfg['metric']}")
            xyz = cfg["point"]
            if isinstance(xyz, dict):
                xyz = [xyz[a] for a in "xyz"]

            def distance(p):
                dx, dy, dz = (F(v - getattr(p, name)) for v, name in zip(xyz, "xyz"))
                if cfg["metric"] == "manhattan":
                    return abs(dx) + abs(dy) + abs(dz)
                if cfg["metric"] == "chebyshev":
                    return np.maximum(np.maximum(abs(dx), abs(dy)), abs(dz))
                d = dx*dx + dy*dy + dz*dz
                return d if cfg["metric"] == "euclidean_squared" else np.sqrt(d)
            return Node(distance)
        raise ValueError(f"Nodo de densidad no soportado: {kind}")
