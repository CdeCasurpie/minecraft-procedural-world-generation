"""Reproduce WorldLab's technical figures from the motor and the Java validation."""
from argparse import ArgumentParser
from base64 import b64encode
from html import escape
import json
from pathlib import Path

import numpy as np

from worldlab.compare import statistics
from worldlab.core import Grid, VERSION
from worldlab.reference import default_climate, default_jar
from worldlab.render import color, png
from worldlab.service import Lab, Selection
from worldlab.worldgen.noise import Perlin
from worldlab.worldgen.rng import Random

ROOT = Path(__file__).resolve().parents[1]
SEED, X, Y, Z = 42, -17, 63, 16
COAL, MUTED, PAPER, GRID = "#1b211a", "#4e594e", "#f9faf6", "#cdd4c9"
GREEN, BLUE, ORANGE = "#395f25", "#245f87", "#9c412d"


def text(x, y, label, *, size=22, fill=COAL, anchor="start"):
    return (f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}" '
            f'text-anchor="{anchor}">{escape(str(label))}</text>')


def rect(x, y, w, h, color, stroke="none"):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}" stroke="{stroke}"/>'


def line(x, y, x2, y2, stroke=GRID, width=1, dash="none"):
    return (f'<path d="M{x} {y}L{x2} {y2}" fill="none" stroke="{stroke}" '
            f'stroke-width="{width}" stroke-dasharray="{dash}"/>')


def image(data, x, y, w, h):
    encoded = b64encode(data).decode("ascii")
    return (f'<image x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="none" '
            f'image-rendering="pixelated" href="data:image/png;base64,{encoded}"/>')


def svg(output, name, title, height, parts):
    content = "\n".join(parts)
    (output / f"fig-{name}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 {height}" '
        f'width="600" height="{height}" font-family="system-ui, sans-serif" role="img">\n'
        f'<title>{escape(title)}</title>\n{rect(0, 0, 600, height, PAPER)}\n{content}\n</svg>\n',
        encoding="utf-8",
    )


def coordinates(output):
    x0, y0, side = 65, 65, 12
    cx, lx = divmod(X, 16)
    cz, lz = divmod(Z, 16)
    items = [
        text(x0 + 8*side, 41, f"Chunk ({cx}, {cz})", anchor="middle"),
        text(x0 + 24*side, 41, f"Chunk ({cx+1}, {cz})", anchor="middle"),
        rect(x0, y0, 16*side, 16*side, "#e4eedb"),
        rect(x0 + 16*side, y0, 16*side, 16*side, "#edf1eb"),
    ]
    for i in range(33):
        items.append(line(x0+i*side, y0, x0+i*side, y0+16*side, GREEN if i % 16 == 0 else GRID))
    for i in range(17):
        items.append(line(x0, y0+i*side, x0+32*side, y0+i*side))
    bx, bz = x0+lx*side, y0+lz*side
    items.extend([
        rect(bx, bz, side, side, GREEN),
        line(bx+side/2, bz+side, 485, 117, GREEN, 2),
        text(491, 124, f"({lx}, {lz})", size=20, fill=GREEN),
        text(x0, 286, "X −32", anchor="middle"),
        text(x0+16*side, 286, "−16", anchor="middle"),
        text(x0+32*side, 286, "0 →", anchor="middle"),
        text(8, y0+6, "Z 16", size=18),
        text(21, y0+16*side+7, "32", size=18),
    ])
    svg(output, "coordenadas", "Coordenadas negativas y cuadrícula de dos chunks", 310, items)


def wave_plot(output, terrain):
    xs = np.arange(-256, 257)
    streams = Random.from_seed(SEED).positional()
    low = Perlin(streams.named("worldlab:figure_low")).sample(xs/96, Y/96, Z/96)
    high = .45 * Perlin(streams.named("worldlab:figure_high")).sample(xs/24, Y/24, Z/24)
    offset_node = terrain.graph.compile("minecraft:overworld/offset")
    offset = terrain.evaluate(offset_node, xs, [Y], np.full_like(xs, Z))[0]
    items = [text(28, 36, "Dos escalas de ruido y su suma"), text(28, 263, "Salida del nodo overworld/offset")]
    for top, series in ((59, [(low, BLUE), (high, ORANGE), (low+high, GREEN)]), (281, [(offset, GREEN)])):
        lo = min(0, min(float(row.min()) for row, _ in series))
        hi = max(0, max(float(row.max()) for row, _ in series))
        scale = 118 / (hi-lo)
        for i, val in enumerate((lo, 0., hi)):
            y = round(top+118-(val-lo)*scale, 1)
            if i == 1 and (abs(val-lo)*scale < 15 or abs(hi-val)*scale < 15):
                continue
            items.extend((line(75, y, 565, y), text(65, y+5, f"{val:.2f}", size=17, anchor="end")))
        for row, shade in series:
            points = " ".join(f"{x:.1f},{top+118-(v-lo)*scale:.1f}" for x, v in zip(np.linspace(75, 565, len(xs)), row))
            items.append(f'<polyline points="{points}" stroke="{shade}" stroke-width="2.4" fill="none"/>')
    for x, label in ((75, "−256"), (320, "0"), (565, "256 X")):
        items.append(text(x, 430, label, size=18, anchor="middle"))
    for x, label, shade in ((80, "Baja", BLUE), (224, "Alta × 0,45", ORANGE), (431, "Suma", GREEN)):
        items.extend((line(x, 208, x+24, 208, shade, 3), text(x+32, 215, label, size=19)))
    svg(output, "ruido", "Ondas de Perlin y salida de la spline de relieve", 450, items)


def section_plots(output, lab):
    x0, count, ymin, ymax = X-64, 128, -64, 160
    items = []
    for top, stage, label in ((42, "relief", "A · Relieve antes de cuevas"), (275, "density", "B · Densidad final")):
        source = lab.prediction(Selection("predicted", SEED, stage, Y, "OCEAN_FLOOR"))
        section = source.section(x0, Z, "x", count, 1, ymin, ymax, density=True)
        items.extend((
            text(58, top-10, label),
            image(png(section, "density", vertical=True), 58, top, 510, 153),
            text(48, top+13, "160", size=18, anchor="end"),
            text(48, top+153, "−64", size=18, anchor="end"),
            line(58+510*64.5/count, top, 58+510*64.5/count, top+153, "#fff", 2, "4 4"),
            text(58, top+178, "−81", size=18), text(313, top+178, "−17", size=18, anchor="middle"),
            text(568, top+178, "46 X", size=18, anchor="end"),
        ))
    svg(output, "densidad", "Dos cortes de densidad sobre Z igual a 16", 470, items)
    blocks = lab.prediction(Selection("predicted", SEED, "material", Y, "OCEAN_FLOOR")).section(
        x0, Z, "x", count, 1, ymin, ymax)
    plot = [
        text(58, 35, "Bloques de la paleta didáctica"),
        image(png(blocks, "blocks", vertical=True), 58, 49, 510, 159),
        text(46, 63, "160", size=18, anchor="end"), text(46, 208, "−64", size=18, anchor="end"),
        line(58, 118, 568, 118, "#a3d6f4", 2, "4 4"),
        text(58, 234, "−81"), text(568, 234, "46 X", anchor="end"),
        text(58, 265, "Línea discontinua: límite superior del agua (Y 63)", size=19, fill=BLUE),
    ]
    svg(output, "materiales", "Corte de bloques de WorldLab y referencia del nivel marino", 285, plot)


def biome_maps(output, lab):
    grid = Grid(-272, -240, 128, 128, 4)
    items, known = [], set()
    for x, y in ((32, 64), (318, -32)):
        sel = Selection("predicted", SEED, "density", y, "OCEAN_FLOOR")
        layer = lab.map(sel, grid, "biome")
        known.update(np.unique(layer.values))
        items.extend((text(x, 38, f"Y = {y}"), image(png(layer, "biome"), x, 48, 250, 250)))
    for i, name in enumerate(sorted(known)):
        x, y = 32 + i % 2 * 286, 321 + i // 2 * 27
        fill = "#%02x%02x%02x" % color(str(name), True)
        items.extend((rect(x, y-14, 15, 15, fill, GRID), text(x+23, y, str(name).split(":")[1], size=18)))
    base = 327 + (len(known)+1)//2*27
    items.extend((
        line(32, base, 568, base),
        text(32, base+45, "1 celda quart"),
        text(32, base+74, "4 bloques por eje", size=19),
        text(32, base+99, "64 posiciones de bloque", size=19),
    ))
    ox, oy = 464, base+25
    for points, shade in (
        ([(ox, oy), (ox+48, oy+24), (ox, oy+48), (ox-48, oy+24)], "#daebcc"),
        ([(ox-48, oy+24), (ox, oy+48), (ox, oy+96), (ox-48, oy+72)], "#abd18e"),
        ([(ox, oy+48), (ox+48, oy+24), (ox+48, oy+72), (ox, oy+96)], "#8ebd6a"),
    ):
        corners = " ".join(f"{x},{y}" for x, y in points)
        items.append(f'<polygon points="{corners}" fill="{shade}" stroke="{GREEN}"/>')
    for i in (1, 2, 3):
        h, d = i*6, i*12
        items.extend((
            line(ox+d, oy+h, ox+d-48, oy+h+24, GREEN),
            line(ox-d, oy+h, ox-d+48, oy+h+24, GREEN),
            line(ox-d, oy+48-h, ox-d, oy+96-h, GREEN),
            line(ox+d, oy+48-h, ox+d, oy+96-h, GREEN),
            line(ox-48, oy+24+d, ox, oy+48+d, GREEN),
            line(ox+48, oy+24+d, ox, oy+48+d, GREEN),
        ))
    svg(output, "biomas", "Dos mapas de bioma a distintas alturas y una celda quart", base+138, items)


def validation(output, lab, report):
    data = json.loads(report.read_text(encoding="utf-8"))
    if data["version"] != VERSION or not data["passed"]:
        raise ValueError("El informe no es una validación exitosa de esta versión")
    rows = data["results"]
    total = sum(row["n"] for row in rows)
    grid = Grid(-20, -20, 40, 40)
    sel = Selection("compare", SEED, "density", Y, "OCEAN_FLOOR")
    delta = lab.map(sel, grid, "delta")
    stats = statistics(delta)
    if not stats["n"]:
        raise ValueError("La captura Java no cubre la ventana de validación")
    sign = sum(row["density_sign_exact"] for row in rows)
    heights = sum(row["density_height"]["exact"] for row in rows)
    biomes = sum(row["biome_quart_exact"] for row in rows)
    items = [
        text(24, 38, "Δ de alturas · Python − captura Java"),
        image(png(delta, "delta"), 24, 56, 216, 216),
        text(265, 88, "Columnas comparables", size=20),
        text(265, 124, f"{stats['n']} de {stats['total']}"),
        text(265, 163, f"{stats['exact']} alturas exactas", size=20),
        text(265, 197, f"MAE: {stats['mae']:.2f} bloques", size=20),
        text(265, 237, "Rayado: fuera de la captura", size=18),
        text(24, 307, f"Corpus del oráculo · {len(rows)} semillas, {total} puntos", size=21),
        text(24, 340, f"Signo {sign}/{total} · Altura {heights}/{total} · Bioma {biomes}/{total}", size=20),
    ]
    svg(output, "validacion", "Mapa de diferencias con captura Java y métricas del oráculo", 362, items)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "worldlab/static")
    parser.add_argument("--jar", type=Path, default=default_jar())
    parser.add_argument("--climate", type=Path, default=default_climate())
    parser.add_argument("--snapshot", type=Path, default=ROOT / ".build/java-reference")
    parser.add_argument("--report", type=Path, default=ROOT / ".build/oracle-26.3.json")
    args = parser.parse_args()
    lab = Lab(args.jar, args.climate, args.snapshot)
    if not args.climate.is_file() or not lab.info()["snapshot"]["reference"]:
        parser.error("se necesita la tabla climática y una captura de referencia Java")
    args.output.mkdir(parents=True, exist_ok=True)
    coordinates(args.output)
    wave_plot(args.output, lab.prediction(Selection("predicted", SEED, "density", Y, "OCEAN_FLOOR")).terrain)
    section_plots(args.output, lab)
    biome_maps(args.output, lab)
    validation(args.output, lab, args.report)


if __name__ == "__main__":
    main()
