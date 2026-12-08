"""Mide el servidor local y el motor por separado (sin Minecraft en ejecución)."""
from __future__ import annotations

from argparse import ArgumentParser
import json
from pathlib import Path
import platform
import resource
from threading import Thread
from time import perf_counter
from urllib.request import urlopen

import numpy as np

from worldlab.core import Grid
from worldlab.reference import default_climate, default_jar
from worldlab.server import LabHTTPServer
from worldlab.service import Lab, Selection


def measure(fn, n):
    results = []
    for i in range(n):
        t = perf_counter()
        fn(i)
        results.append((perf_counter() - t)*1000)
    return {label: round(float(np.percentile(results, q)), 3)
            for label, q in (("p50_ms", 50), ("p95_ms", 95), ("max_ms", 100))}


def run(n):
    lab = Lab(default_jar(), default_climate())
    with LabHTTPServer(lab, 0) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        path = "/api/tile?seed=42&layer=height&size=8&step=8&z=-64"

        def get(x):
            with urlopen(server.url + path + f"&x={x}", timeout=30) as resp:
                if not resp.read().startswith(b"\x89PNG"):
                    raise ValueError("La ruta de tesela no devolvió un PNG")

        try:
            first = measure(lambda _: get(-64), 1)
            cold = measure(lambda i: get(i*64), n)
            warm = measure(lambda i: get(i*64), n)
        finally:
            server.shutdown()
            thread.join()
    selection = Selection("predicted", 42, "density", 64, "OCEAN_FLOOR")
    region = measure(lambda i: lab.map(selection, Grid(-64+i*7, -64, 128, 128), "height"), 2)
    cpu = platform.processor()
    info = Path("/proc/cpuinfo")
    if info.is_file():
        cpu = next((l.split(":",1)[1].strip() for l in info.read_text().splitlines()
                    if l.startswith("model name") and ":" in l), cpu)
    return {"cpu": cpu, "python": platform.python_version(), "numpy": np.__version__,
            "tiles_n": n, "cold_process_first_tile": first, "cold_uncached_tile_http": cold,
            "warm_cached_tile_http": warm, "exact_128x128_block_window": region,
            "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2),
            "tile_cache": lab.cache.info()}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--tiles", type=int, default=12)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 1 <= args.tiles <= 100:
        parser.error("--tiles debe estar entre 1 y 100")
    data = json.dumps(run(args.tiles), indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(data)
    print(data, end="")
