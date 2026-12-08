"""Cotejo reproducible Python ↔ funciones del JAR oficial (sin iniciar Minecraft)."""
from __future__ import annotations

import random
from time import perf_counter

import numpy as np

from .core import FIELDS, JAR_SHA1, MAX_Y, MIN_Y, VERSION
from .reference import oracle
from .worldgen.biomes import quantize
from .worldgen.rng import Random, signed
from .worldgen.terrain import load_terrain, top_solid


POINTS = [(0, 64, 0), (-1, 63, -1), (-16, -64, -16), (-17, 63, 16), (15, -60, 15),
          (16, 65, 16), (-513, 0, 511), (-512, 4, 512), (960, 319, 321), (-14000, 25, 9776)]


def verify(jar, table, seeds, n):
    results = []
    all_ok = True
    for seed in seeds:
        start = perf_counter()
        rng = random.Random(271828)
        coords = POINTS + [(rng.randint(-6000, 6000), rng.randint(MIN_Y, MAX_Y), rng.randint(-6000, 6000))
                           for _ in range(n)]
        rows = oracle(jar, "probe", seed, points="".join(f"{x} {y} {z}\n" for x, y, z in coords))
        if len(rows) != len(coords) + 1 or rows[0][0] != "rng":
            raise ValueError("Oráculo devolvió un conjunto incompleto")
        terrain = load_terrain(jar, table, seed)
        rng_python = Random.from_seed(seed)
        rng_ok = [signed(rng_python.bits()) for _ in range(3)] == list(map(int, rows[0][1:]))
        levels = np.arange(MIN_Y, MAX_Y + 1)
        points = np.array(coords)
        cols = terrain.rows(points[:, 0], levels, points[:, 2])
        heights = top_solid(cols > 0, levels) + 1
        del cols
        density_errors, noise_errors, height_errors, base_col_delta = [], [], [], []
        field_errors = np.zeros(6, dtype=np.int64)
        field_matches = np.zeros(6, dtype=np.int64)
        biome_count = sign_matches = 0
        mismatches = []
        noise = terrain.bank.get("minecraft:continentalness")
        for i, (row, (x, y, z)) in enumerate(zip(rows[1:], coords)):
            kind, jx, jy, jz, jnoise, jdensity, *tail = row
            if kind != "point" or tuple(map(int, (jx, jy, jz))) != (x, y, z):
                raise ValueError("Orden y coordenadas del oráculo no coinciden")
            # Probe single points as well: direct sampler and bulk path can differ
            # by float rounding, so keep both observed contracts visible.
            density = float(terrain.rows([x], [y], [z])[0, 0])
            sign_matches += (density > 0) == (float(jdensity) > 0)
            density_errors.append(abs(density - float(jdensity)))
            noise_errors.append(abs(float(noise.sample(x, y, z)) - float(jnoise)))
            climate = terrain.climate(x, y, z)
            q = quantize(climate)[0, 0]
            e = np.abs(q - np.array(tail[:6], dtype=np.int64))
            field_errors = np.maximum(e, field_errors)
            field_matches += e == 0
            biome = terrain.table.lookup(climate)[0, 0] if terrain.table is not None else None
            biome_count += biome == tail[6]
            height_errors.append(int(heights[i]) - int(tail[7]))
            base_col_delta.append(int(heights[i]) - int(tail[8]))
            if biome != tail[6] or height_errors[-1] != 0 or np.any(e > 1):
                if len(mismatches) < 12:
                    mismatches.append({"xyz": [x, y, z], "biome_python": biome, "biome_java": tail[6],
                                       "density_height_delta": height_errors[-1]})

        def metric(items):
            a = np.abs(items)
            return {"exact": int((a == 0).sum()), "within1": int((a <= 1).sum()),
                    "mae": float(a.mean()), "max": int(a.max())}

        # The hard gate is equivalent density/height; base columns with
        # aquifers are a different stage and are explicitly informational.
        ok = (rng_ok and terrain.table is not None and max(density_errors) <= 2e-5
              and max(noise_errors) <= 2e-6 and sign_matches == len(coords)
              and not any(height_errors) and field_errors.max() <= 1
              and biome_count >= 0.97 * len(coords))
        all_ok &= ok
        results.append({"seed": str(seed), "n": len(coords), "rng_exact": rng_ok,
                        "noise_max_error": max(noise_errors), "density_max_error": max(density_errors),
                        "density_sign_exact": sign_matches, "density_height": metric(height_errors),
                        "climate_exact": dict(zip(FIELDS, map(int, field_matches))),
                        "climate_max_error_quantized": dict(zip(FIELDS, map(int, field_errors))),
                        "biome_quart_exact": biome_count, "different_stage_java_base_column": metric(base_col_delta),
                        "examples": mismatches, "passed": bool(ok), "seconds": round(perf_counter()-start, 3)})
    return {"version": VERSION, "jar_sha1": JAR_SHA1, "preset": "minecraft:normal",
            "coordinates": {"fixed": POINTS, "random_seed": 271828, "random_count_per_seed": n},
            "passed": bool(all_ok), "results": results}
