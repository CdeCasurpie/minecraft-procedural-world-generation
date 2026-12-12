"""Exercise the static edition over HTTP, under a GitHub Pages-style subpath."""
from argparse import ArgumentParser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SLUG = "minecraft-procedural-world-generation"


def check(url, executable):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable, headless=True, args=[
            "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
        ])
        page = browser.new_page(viewport={"width": 1120, "height": 730}, reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(url.rstrip("/") + "/#validacion")
            figure = page.locator("#validacion img")
            expect(figure).to_be_visible()
            assert figure.evaluate("(img) => img.decode().then(() => img.naturalWidth)") == 600
            expect(page.locator("#validacion")).to_contain_text("848 de 850")
            page.goto(url.rstrip("/") + "/#demo")
            atlas = page.frame_locator("#demo-2d")
            expect(atlas.locator("html")).to_have_attribute("data-tiles", re.compile(r"^[1-9]\d*$"), timeout=120000)
            atlas.locator("#layer").select_option("biome")
            expect(atlas.locator("#layer-note")).to_contain_text("Biomas orientativos")
            atlas.locator("#jump-x").fill("-17")
            atlas.locator("#jump-z").fill("16")
            atlas.locator("#jump").click()
            expect(atlas.locator("#point")).to_contain_text("Densidad:", timeout=40000)
            expect(atlas.locator("#cut")).to_be_visible(timeout=40000)
            atlas.locator("#compare").click()
            expect(atlas.locator(".pane-name")).to_have_count(3)
            atlas.locator("#metrics").click()
            expect(atlas.locator("#metric-summary")).to_contain_text("MAE", timeout=40000)

            page.get_by_role("button", name="Explorador 3D").click()
            explorer = page.frame_locator("#demo-3d")
            game = explorer.locator("#game")
            expect(game).to_have_attribute("data-ready", "true", timeout=120000)
            explorer.locator("#enter-game").click()
            game.press("KeyF")
            expect(explorer.locator("#move-mode")).to_have_text("VUELO")
            game.press("KeyP")
            trace = explorer.locator("#trace-view")
            expect(trace).to_have_attribute("data-spp", re.compile(r"^[1-9]\d*$"), timeout=30000)
            assert not errors, errors
            print("Pages: teselas, biomas, inspector/corte, comparación, vuelo y trazador CPU OK.")
        finally:
            browser.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--executable")
    parser.add_argument("--url", help="Check a deployed site instead of running a local file server")
    args = parser.parse_args()
    if args.url:
        check(args.url, args.executable)
    else:
        with TemporaryDirectory() as tmp:
            run([sys.executable, ROOT / "tools/build_pages.py", "--output", Path(tmp) / SLUG], check=True)
            handler = partial(SimpleHTTPRequestHandler, directory=tmp)
            with ThreadingHTTPServer(("127.0.0.1", 0), handler) as http:
                worker = Thread(target=http.serve_forever, daemon=True)
                worker.start()
                try:
                    check(f"http://127.0.0.1:{http.server_port}/{SLUG}/", args.executable)
                finally:
                    http.shutdown()
                    worker.join()
