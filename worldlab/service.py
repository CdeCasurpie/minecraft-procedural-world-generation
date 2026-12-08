"""Fuente, configuración de captura y operaciones que comparten CLI y HTTP."""
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from .anvil.region import Snapshot, validate_update
from .anvil.source import Observed
from .compare import differences, statistics
from .core import FIELDS, HEIGHTMAPS, VERSION, Status, locate
from .tiles import TileCache
from .worldgen.terrain import Predicted, load_terrain

GEN_LAYERS = ("height", "surface", "biome", "density", *FIELDS, "peaks")
OBS_LAYERS = ("height", "surface", "biome")


@dataclass(frozen=True)
class Selection:
    mode: str
    seed: int
    stage: str
    y: int
    heightmap: str


class Lab:
    def __init__(self, jar, climate, snapshot=None, *, x=0, z=0):
        self.jar = Path(jar).expanduser().resolve()
        self.climate = Path(climate).expanduser().resolve()
        self._snapshot_path = Path(snapshot).expanduser().absolute() if snapshot else None
        self._active = Snapshot(self._snapshot_path.resolve(strict=True)) if snapshot else None
        self._active_lock = Lock()
        self._replace_lock = Lock()
        self._loaded = datetime.now(timezone.utc).isoformat() if snapshot else None
        self.center = (x, z)
        self.cache = TileCache()

    @property
    def snapshot(self):
        with self._active_lock:
            return self._active

    def info(self):
        with self._active_lock:
            snap, loaded = self._active, self._loaded
        snapshot = snap.info() if snap else None
        if snapshot:
            snapshot.update(loaded=loaded, center=snap.center(), synthetic=(snap.path / "DEMO.txt").is_file(),
                            reference=(snap.path / "WORLDLAB_REFERENCE.json").is_file())
        return {"version": VERSION, "jar": self.jar.is_file(), "climate": self.climate.is_file(),
                "snapshot": snapshot, "center": self.center, "cache": self.cache.info()}

    def refresh(self):
        with self._replace_lock:
            old = self.snapshot
            if old is None:
                raise ValueError("No hay captura configurada")
            candidate = Snapshot(self._snapshot_path.resolve(strict=True), old.revision + 1, strict=True)
            changed = validate_update(old, candidate)
            if changed or old.path != candidate.path:
                with self._active_lock:
                    self._active = candidate
                    self._loaded = datetime.now(timezone.utc).isoformat()
        return {"changedRegions": len(changed), **self.info()}

    def prediction(self, selection):
        if not self.jar.is_file():
            raise ValueError("No se encontró el JAR 26.3; usa --jar o el modo Captura")
        return Predicted(load_terrain(self.jar, self.climate, selection.seed), selection.stage)

    def observation(self):
        if (snapshot := self.snapshot) is None:
            raise ValueError("No hay captura; inicia worldlab serve con --snapshot")
        return Observed(snapshot)

    def source(self, selection):
        return self.observation() if selection.mode == "observed" else self.prediction(selection)

    def map(self, selection, grid, layer, *, observed=None):
        mode, y, height = selection.mode, selection.y, selection.heightmap
        if layer == "delta":
            if mode != "compare":
                raise ValueError("Diferencia requiere el modo Comparar")
            o = (observed or self.observation()).map(grid, "height", y, height)
            if not (o.status == Status.PRESENT).any():
                return o  # never generate into the holes of an observed map
            p = self.prediction(selection).map(grid, "height", y, height)
            return differences(p, o)
        valid = OBS_LAYERS if mode == "observed" else GEN_LAYERS
        if layer not in valid:
            raise ValueError(f"Capa no disponible para {mode}: {layer}")
        if mode == "observed":
            return (observed or self.observation()).map(grid, layer, y, height)
        if height not in HEIGHTMAPS[:2] and layer in ("height", "surface"):
            raise ValueError("Predicción solo tiene WORLD_SURFACE y OCEAN_FLOOR estimados")
        return self.prediction(selection).map(grid, layer, y, height)

    def inspect(self, sel, x, z):
        cx, cz, lx, lz = locate(x, z)
        details = {"x": x, "y": sel.y, "z": z, "chunk": [cx, cz], "local": [lx, lz],
                   "region": [cx//32, cz//32], "heightmap": sel.heightmap}
        if sel.mode in ("predicted", "compare"):
            details["predicted"] = self.prediction(sel).inspect(x, sel.y, z, sel.heightmap)
        if sel.mode in ("observed", "compare"):
            details["observed"] = self.observation().inspect(x, sel.y, z, sel.heightmap)
        return details

    def comparison(self, sel, grid):
        return statistics(self.map(sel, grid, "delta"))

    def tile_key(self, sel, grid, layer, observed=None):
        revisions = ()
        if observed:
            snap = observed.snapshot
            x0, z0 = grid.x//512, grid.z//512
            x1 = (grid.x + (grid.width-1)*grid.step)//512
            z1 = (grid.z + (grid.height-1)*grid.step)//512
            revisions = tuple(
                snap.regions[key].identity if key in snap.regions else ("missing", snap.problems.get(key))
                for key in ((xx, zz) for zz in range(z0, z1+1) for xx in range(x0, x1+1))
            )
        y = sel.y if layer in (*FIELDS, "density", "biome", "peaks") else 0
        # Flatten the selection so irrelevant controls don't invalidate tiles.
        return (sel.mode, sel.seed if sel.mode != "observed" else 0,
                sel.stage if sel.mode != "observed" else "", y,
                sel.heightmap if layer in ("height", "surface", "delta") else "", grid, layer, revisions)
