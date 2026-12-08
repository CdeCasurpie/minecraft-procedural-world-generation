"""Comandos: iniciar visor, crear captura sintética, consultar, verificar y renderizar."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from subprocess import Popen, DEVNULL, SubprocessError
import sys

from .anvil.chunk import decoded_hash
from .anvil.demo import create_demo
from .anvil.region import Snapshot
from .core import Grid, HEIGHTMAPS, LIMIT, MAX_Y, MIN_Y, seed64
from .export import tileset
from .reference import default_climate, default_jar, export_climate, java_snapshot
from .render import png
from .server import LabHTTPServer, selection
from .service import GEN_LAYERS, Lab
from .verify import verify
from .worldgen.terrain import STAGES


def inputs(parser, *, snapshots=False):
    parser.add_argument("--jar", type=Path, default=default_jar(), help="Cliente vanilla 26.3 oficial")
    parser.add_argument("--climate", type=Path, default=default_climate(), help="Tabla climática local")
    if snapshots:
        parser.add_argument("--snapshot", type=Path, help="Copia inmutable de un mundo de Java 26.3")


def query(parser, *, area=False):
    inputs(parser, snapshots=True)
    parser.add_argument("--seed", type=seed64, default=42)
    parser.add_argument("--mode", choices=("predicted", "observed", "compare"), default="predicted")
    parser.add_argument("--stage", choices=STAGES, default="density")
    parser.add_argument("--x", type=int, default=0)
    parser.add_argument("--z", type=int, default=0)
    parser.add_argument("--y", type=int, default=64)
    parser.add_argument("--heightmap", choices=HEIGHTMAPS, default="OCEAN_FLOOR")
    if area:
        parser.add_argument("--width", type=int, default=32)
        parser.add_argument("--height", type=int, default=32)
        parser.add_argument("--step", type=int, default=4)


def new_output(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        file.write(data)


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="worldlab", description=__doc__)
    modes = parser.add_subparsers(dest="command", required=True)
    prep = modes.add_parser("prepare", help="Extraer de Java 26.3 la tabla local de biomas sin abrir Minecraft")
    inputs(prep)
    demo = modes.add_parser("demo", help="Escribir una nueva captura sintética (no jugable)")
    demo.add_argument("output", type=Path)
    demo.add_argument("--radius", type=int, default=3)
    demo.add_argument("--edited", action="store_true")
    sample = modes.add_parser("java-snapshot", help="Serializar columnas base del JAR 26.3, no un mundo jugable")
    sample.add_argument("--jar", type=Path, default=default_jar())
    sample.add_argument("--seed", type=seed64, default=42)
    sample.add_argument("--cx", type=int, default=-1)
    sample.add_argument("--cz", type=int, default=-1)
    sample.add_argument("--size", type=int, default=2, choices=(1, 2, 3, 4))
    sample.add_argument("output", type=Path)
    serve = modes.add_parser("serve", help="Ejecutar la UI local")
    inputs(serve, snapshots=True)
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--seed", type=seed64, default=42)
    serve.add_argument("--x", type=int, default=0)
    serve.add_argument("--z", type=int, default=0)
    serve.add_argument("--open", action="store_true", help="Intentar xdg-open; la URL siempre se imprime")
    serve.add_argument("--verbose", action="store_true")
    point = modes.add_parser("point", help="Consultar bloque, bioma, densidad y coordenadas en JSON")
    query(point)
    render = modes.add_parser("render", help="Generar PNG sin escritorio")
    query(render, area=True)
    render.add_argument("--layer", choices=(*GEN_LAYERS, "delta", "blocks", "slice_density"), default="height")
    render.add_argument("--axis", choices=("x", "z"), default="x")
    render.add_argument("--ymin", type=int, default=MIN_Y)
    render.add_argument("--ymax", type=int, default=160)
    render.add_argument("--scale", type=int, default=6)
    render.add_argument("output", type=Path)
    exp = modes.add_parser("export", help="Exportar tesela por paleta/RLE para otro motor")
    query(exp, area=True)
    exp.add_argument("--layer", choices=("height", "surface", "biome"), default="height")
    exp.add_argument("output", type=Path)
    test = modes.add_parser("verify", help="Cotejar Python con el JAR Java 26.3 verificado")
    inputs(test)
    test.add_argument("--seed", type=seed64, action="append")
    test.add_argument("--samples", type=int, default=64)
    test.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        command = args.command
        if command == "prepare":
            n = export_climate(args.jar, args.climate)
            print(f"Tabla climática 26.3 preparada: {n} cajas · {args.climate}")
            return 0
        if command == "demo":
            create_demo(args.output, args.radius, edited=args.edited)
            print(f"Captura sintética creada: {args.output}")
            return 0
        if command == "java-snapshot":
            Grid(args.cx * 16, args.cz * 16, args.size * 16, args.size * 16)
            expected = java_snapshot(args.jar, args.output, args.seed, args.cx, args.cz, args.size)
            decoded = Snapshot(args.output.resolve(strict=True), strict=True)
            for (cx, cz), digest in expected.items():
                result = decoded.get(cx, cz)
                if result.chunk is None or decoded_hash(result.chunk) != digest:
                    raise ValueError(f"El lector no coincide con Java en el chunk {cx},{cz}: {result.message}")
            print(f"Captura de referencia Java 26.3: {args.output} · {len(expected)} chunks validados con SHA-256")
            return 0
        if command == "verify":
            if not 0 <= args.samples <= 2048:
                raise ValueError("--samples debe estar entre 0 y 2048 por semilla")
            if not args.climate.is_file():
                export_climate(args.jar, args.climate)
            result = verify(args.jar, args.climate, args.seed or [0, 42, -1], args.samples)
            payload = json_bytes(result)
            if args.output:
                new_output(args.output, payload)
                print(args.output)
            else:
                sys.stdout.buffer.write(payload)
            return 0 if result["passed"] else 1
        if command == "serve":
            if not 0 <= args.port <= 65535:
                raise ValueError("Puerto inválido")
            Grid(args.x, args.z, 1, 1)
            lab = Lab(args.jar, args.climate, args.snapshot, x=args.x, z=args.z)
            if not lab.jar.is_file() and lab.snapshot is None:
                raise ValueError("No se encontró Java 26.3 ni se configuró una captura con --snapshot")
            with LabHTTPServer(lab, args.port, args.seed) as http:
                http.verbose = args.verbose
                print(f"WorldLab · {http.url} · Ctrl+C para cerrar", flush=True)
                if not lab.climate.is_file() and lab.jar.is_file():
                    print("Sin tabla de biomas. Usa worldlab prepare para habilitar la capa.", flush=True)
                if args.open:
                    try:
                        Popen(["xdg-open", http.url], stdout=DEVNULL, stderr=DEVNULL)
                    except OSError:
                        print("Abre la URL manualmente; xdg-open no está disponible.", flush=True)
                try:
                    http.serve_forever()
                except KeyboardInterrupt:
                    pass
            return 0
        lab = Lab(args.jar, args.climate, args.snapshot)
        sel = selection(vars(args), args.seed)
        Grid(args.x, args.z, 1, 1)
        if command == "point":
            sys.stdout.buffer.write(json_bytes(lab.inspect(sel, args.x, args.z)))
            return 0
        if command == "render" and not 1 <= args.scale <= 12:
            raise ValueError("--scale debe estar entre 1 y 12")
        if command == "render" and args.layer in ("blocks", "slice_density"):
            if not MIN_Y <= args.ymin <= args.ymax <= MAX_Y:
                raise ValueError("Rango vertical fuera de Overworld")
            Grid(args.x, args.z, args.width if args.axis == "x" else 1,
                 args.width if args.axis == "z" else 1, args.step)
            density = args.layer == "slice_density"
            if density and args.mode == "observed":
                raise ValueError("Una captura no guarda densidad de generación")
            source = lab.source(sel)
            opts = {"density": density} if args.mode != "observed" else {}
            layer = source.section(args.x, args.z, args.axis, args.width, args.step, args.ymin, args.ymax, **opts)
            payload = png(layer, "density" if density else "blocks", vertical=True, scale=args.scale)
        else:
            grid = Grid(args.x, args.z, args.width, args.height, args.step)
            layer = lab.map(sel, grid, args.layer)
            if command == "export":
                payload = json_bytes(tileset(sel, grid, args.layer, layer))
            else:
                payload = png(layer, args.layer, scale=args.scale)
        new_output(args.output, payload)
        print(args.output)
        return 0
    except (ValueError, OSError, SubprocessError) as exc:
        print(f"WorldLab: {exc}", file=sys.stderr)
        return 2
