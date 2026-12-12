"""Smoke test de Chromium real, local y sin perfil del usuario."""
from argparse import ArgumentParser
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter

from playwright.sync_api import expect, sync_playwright

from worldlab.anvil.demo import create_demo
from worldlab.reference import default_climate, default_jar
from worldlab.server import LabHTTPServer
from worldlab.service import Lab


def run(exe, screenshot, snapshot):
    with TemporaryDirectory(prefix="worldlab-e2e-") as temp:
        folder = Path(temp)
        if snapshot is None:
            snapshot = folder / "demo"
            create_demo(snapshot, 2)
        lab = Lab(default_jar(), default_climate(), snapshot)
        with LabHTTPServer(lab, port=0) as server, sync_playwright() as pw:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(executable_path=exe, headless=True)
            page = browser.new_page(viewport={"width": 1360, "height": 900}, device_scale_factor=1)
            page.set_default_timeout(25_000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            try:
                started = perf_counter()
                page.goto(server.url + "/atlas")
                expect(page.locator("html")).to_have_attribute("data-tiles", re.compile(r"^[1-9][0-9]*$"), timeout=25000)
                first = perf_counter() - started
                assert page.locator("#maps canvas").count() == 1
                page.locator("#jump-x").fill("-17")
                page.locator("#jump-z").fill("-1")
                page.locator("#jump").click()
                expect(page.locator("#point")).to_contain_text("Chunk -2, -1")
                expect(page.locator("#point")).to_contain_text("Densidad:")
                expect(page.locator("#cut")).to_be_visible(timeout=25000)
                page.locator("#cut-kind").select_option("density")
                expect(page.locator("#cut-caption")).to_contain_text("Y −64…160")
                page.locator("#seed").fill("-9223372036854775808")
                page.locator("#seed").press("Enter")
                with page.expect_response(lambda r: "/api/point?" in r.url and "seed=-9223372036854775808" in r.url,
                                          timeout=25_000) as checked:
                    page.locator("#jump").click()
                assert checked.value.status == 200
                page.locator("#seed").fill("42")
                page.locator("#apply-seed").click()
                page.locator("#chunks").check()
                pane = page.locator("#maps canvas")
                pane.focus()
                pane.press("ArrowRight")
                assert float(page.locator("#jump-x").input_value()) > -17
                old_lod = page.locator("#lod").inner_text()
                page.locator("#in").click()
                page.locator("#in").click()
                expect(page.locator("#lod")).not_to_have_text(old_lod)
                page.locator("#observed").click()
                expect(page.locator("#source-note")).to_contain_text("No lee cambios")
                page.locator("#jump-x").fill("-1")
                page.locator("#jump-z").fill("-1")
                page.locator("#jump").click()
                expect(page.locator("#point")).to_contain_text("Captura · Disponible")
                expect(page.locator("#point")).to_contain_text("local 15, 15")
                page.locator("#layer").select_option("biome")
                expect(page.locator("#legend")).to_contain_text("4×4×4")
                with page.expect_response(lambda r: r.url.endswith("/api/refresh")) as refreshed:
                    page.locator("#refresh").click()
                assert refreshed.value.status == 200
                page.locator("#compare").click()
                expect(page.locator(".pane-name")).to_have_count(3)
                page.locator("#metrics").click()
                expect(page.locator("#metric-summary")).to_contain_text("256/256 columnas", timeout=25_000)
                expect(page.locator("#metric-summary")).to_contain_text("MAE")
                if screenshot:
                    # Wait for the current neighborhood to finish painting.
                    expect(page.locator("#status")).to_contain_text("LISTO", timeout=50_000)
                    screenshot.parent.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(screenshot), full_page=True)
                assert not errors, errors
                print(f"Chromium: mapa, teclado/zoom, semilla i64, captura, corte, recarga y comparación OK; "
                      f"primera tesela {first:.2f}s")
            finally:
                browser.close()
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--executable", default=os.environ.get("WORLDLAB_CHROMIUM"))
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--snapshot", type=Path)
    args = parser.parse_args()
    run(args.executable, args.screenshot, args.snapshot)
