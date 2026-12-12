"""Vista web local, sin CDN, sin rutas de archivos suministradas por HTTP."""
from __future__ import annotations

import gzip
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import parse_qs, urlsplit

from .core import Grid, HEIGHTMAPS, LIMIT, MAX_Y, MIN_Y, Status, seed64
from .render import png
from .service import Selection
from .tiles import TemporaryTile, TileCache
from .voxels import MAX_CHUNK, MIN_CHUNK, format_info, volume
from .worldgen.terrain import STAGES

STATIC = {
    "/": ("project.html", "text/html; charset=utf-8"),
    "/atlas": ("index.html", "text/html; charset=utf-8"),
    "/editorial.css": ("editorial.css", "text/css; charset=utf-8"),
    "/project.js": ("project.js", "text/javascript; charset=utf-8"),
    "/icono.png": ("icono.png", "image/png"),
    **{f"/fig-{name}.svg": (f"fig-{name}.svg", "image/svg+xml")
       for name in ("coordenadas", "ruido", "densidad", "biomas", "materiales", "validacion")},
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/3d": ("sandbox.html", "text/html; charset=utf-8"),
    "/sandbox.css": ("sandbox.css", "text/css; charset=utf-8"),
    "/sandbox.mjs": ("sandbox.mjs", "text/javascript; charset=utf-8"),
    "/motion.mjs": ("motion.mjs", "text/javascript; charset=utf-8"),
    "/voxel-mesh.mjs": ("voxel-mesh.mjs", "text/javascript; charset=utf-8"),
    "/trace-view.mjs": ("trace-view.mjs", "text/javascript; charset=utf-8"),
    "/trace-worker.mjs": ("trace-worker.mjs", "text/javascript; charset=utf-8"),
    "/trace-core.mjs": ("trace-core.mjs", "text/javascript; charset=utf-8"),
    "/vendor/three.module.min.js": ("vendor/three.module.min.js", "text/javascript; charset=utf-8"),
    "/vendor/three.core.min.js": ("vendor/three.core.min.js", "text/javascript; charset=utf-8"),
    "/vendor/three-LICENSE.txt": ("vendor/three-LICENSE.txt", "text/plain; charset=utf-8"),
}


def integer(args, name, default, lo, hi):
    n = int(args.get(name, default))
    if not lo <= n <= hi:
        raise ValueError(f"{name} fuera de rango [{lo}, {hi}]")
    return n


def choice(args, key, default, options):
    val = args.get(key, default)
    if val not in options:
        raise ValueError(f"{key} no soportado: {val}")
    return val


def selection(args, seed):
    mode = choice(args, "mode", "predicted", ("predicted", "observed", "compare"))
    return Selection(mode, seed64(args.get("seed", seed)), choice(args, "stage", "density", STAGES),
                     integer(args, "y", 64, MIN_Y, MAX_Y),
                     choice(args, "heightmap", "OCEAN_FLOOR", HEIGHTMAPS if mode == "observed" else HEIGHTMAPS[:2]))


class LabHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, lab, port=8765, seed=42):
        self.lab, self.seed = lab, seed
        self.slots = BoundedSemaphore(3)
        self.voxels = TileCache(cap=24 * 1024 * 1024, entries=384)
        super().__init__(("127.0.0.1", port), Handler)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    server_version = "WorldLab/0.3"
    timeout = 15

    def log_message(self, fmt, *args):
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def reply(self, body, kind, status=HTTPStatus.OK, encoding=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        if encoding:
            self.send_header("Content-Encoding", encoding)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        resource = self.path.split("?", 1)[0]
        if resource in ("/", "/atlas", "/3d", "/trace-worker.mjs"):
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        ancestors = "'self'" if resource in ("/atlas", "/3d") else "'none'"
        frames = "'self'" if resource == "/" else "'none'"
        images = "'self' blob: data:" if resource.startswith("/fig-") else "'self' blob:"
        self.send_header("Content-Security-Policy",
                         f"default-src 'none'; script-src 'self'; style-src 'self'; img-src {images}; "
                         f"connect-src 'self'; worker-src 'self'; base-uri 'none'; frame-ancestors {ancestors}; "
                         f"frame-src {frames}; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass  # the browser changed scene or closed the tab

    def json(self, obj, status=HTTPStatus.OK):
        self.reply(json.dumps(obj, ensure_ascii=False, allow_nan=False).encode(),
                   "application/json; charset=utf-8", status)

    def local(self):
        expected = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") != expected or self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.json({"error": "Visor limitado al origen local"}, HTTPStatus.FORBIDDEN)
            return False
        return True

    def do_POST(self):
        if not self.local():
            return
        if self.path != "/api/refresh":
            return self.json({"error": "Ruta desconocida"}, HTTPStatus.NOT_FOUND)
        if self.headers.get("Origin") != self.server.url:
            return self.json({"error": "Origen de recarga no autorizado"}, HTTPStatus.FORBIDDEN)
        if self.headers.get("Content-Length", "0") != "0":
            return self.json({"error": "La recarga no recibe datos"}, HTTPStatus.BAD_REQUEST)
        try:
            self.json(self.server.lab.refresh())
        except (ValueError, OSError) as exc:
            self.json({"error": str(exc)}, HTTPStatus.CONFLICT)

    def do_GET(self):
        if not self.local():
            return
        try:
            route = urlsplit(self.path)
            args = {k: v[-1] for k, v in parse_qs(route.query, max_num_fields=16).items()}
            self.dispatch(route.path, args)
        except (ValueError, OSError) as exc:
            self.json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)

    def dispatch(self, path, args):
        lab = self.server.lab
        if path in STATIC:
            name, mime = STATIC[path]
            return self.reply((Path(__file__).parent / "static" / name).read_bytes(), mime)
        if path == "/api/info":
            return self.json({**lab.info(), "seed": str(self.server.seed)})
        if path == "/api/voxel-info":
            return self.json(format_info())
        if path not in ("/api/tile", "/api/point", "/api/cut", "/api/metrics", "/api/voxels"):
            return self.json({"error": "Ruta desconocida"}, HTTPStatus.NOT_FOUND)
        sel = selection(args, self.server.seed)
        x, z = (integer(args, axis, 0, -LIMIT, LIMIT-1) for axis in ("x", "z"))
        if not self.server.slots.acquire(timeout=8):
            return self.json({"error": "Motor ocupado; reintenta"}, HTTPStatus.SERVICE_UNAVAILABLE)
        try:
            if path == "/api/voxels":
                cx = integer(args, "cx", 0, MIN_CHUNK, MAX_CHUNK)
                cz = integer(args, "cz", 0, MIN_CHUNK, MAX_CHUNK)
                key = (sel.seed, cx, cz)

                def generate_volume():
                    terrain = lab.prediction(sel).terrain
                    return gzip.compress(volume(terrain, cx, cz), compresslevel=3, mtime=0)

                body = self.server.voxels.get(key, generate_volume)
                return self.reply(body, "application/octet-stream", encoding="gzip")
            if path == "/api/point":
                return self.json(lab.inspect(sel, x, z))
            step = integer(args, "step", 1, 1, 64)
            if path == "/api/cut":
                axis = choice(args, "axis", "x", ("x", "z"))
                width = integer(args, "width", 128, 1, 128)
                Grid(x, z, width if axis == "x" else 1, width if axis == "z" else 1, step)
                ymin, ymax = integer(args, "ymin", MIN_Y, MIN_Y, MAX_Y), integer(args, "ymax", 160, MIN_Y, MAX_Y)
                if ymax < ymin:
                    raise ValueError("Se requiere ymin ≤ ymax")
                source = lab.source(sel)
                kind = choice(args, "cut", "blocks", ("blocks", "density") if sel.mode != "observed" else ("blocks",))
                options = {"density": kind == "density"} if sel.mode != "observed" else {}
                return self.reply(png(source.section(x, z, axis, width, step, ymin, ymax, **options),
                                      kind, vertical=True), "image/png")
            size = integer(args, "size", 16, 1, 32 if path == "/api/metrics" else 16)
            grid = Grid(x, z, size, size, step)
            if path == "/api/metrics":
                return self.json(lab.comparison(sel, grid))
            kind = args.get("layer", "height")
            obs = lab.observation() if sel.mode == "observed" or kind == "delta" else None
            key = lab.tile_key(sel, grid, kind, obs)

            def generate():
                layer = lab.map(sel, grid, kind, observed=obs)
                body = png(layer, kind)
                return TemporaryTile(body) if obs and (layer.status == Status.UNAVAILABLE).any() else body

            blob = lab.cache.get(key, generate)
            return self.reply(blob, "image/png")
        finally:
            self.server.slots.release()
