"""Recorre la demo 3D en Chromium local con WebGL por software."""
from argparse import ArgumentParser
import math
import os
from pathlib import Path
import re
from threading import Thread
from time import monotonic, sleep

from playwright.sync_api import expect, sync_playwright

from worldlab.reference import default_climate, default_jar
from worldlab.server import LabHTTPServer
from worldlab.service import Lab


def until(fn, note, timeout=15):
    end = monotonic() + timeout
    while monotonic() < end:
        if fn():
            return
        sleep(.07)
    raise AssertionError(note)


def run(executable, screenshot):
    lab = Lab(default_jar(), default_climate())
    with LabHTTPServer(lab, 0) as server, sync_playwright() as pw:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        browser = pw.chromium.launch(executable_path=executable, headless=True,
                                     args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1280, "height": 850}, device_scale_factor=1)
        page.set_default_timeout(20000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto(server.url + "/atlas?seed=42&x=-17&z=16")
            expect(page.locator("#open-3d")).to_have_attribute("href", "/3d?seed=42&x=-17&z=16")
            page.locator("#open-3d").click()
            expect(page).to_have_url(re.compile(r"/3d\?"))
            c = page.locator("#game")
            expect(c).to_have_attribute("data-ready", "true", timeout=30_000)
            start_at = lambda axis: float(c.get_attribute(f"data-{axis}"))
            page.locator("#enter-game").click()
            expect(page.locator("#welcome")).to_be_hidden()
            expect(c).to_have_attribute("data-pointer", "free")
            assert page.evaluate("document.scrollingElement.scrollHeight === innerHeight")
            box = c.bounding_box()
            page.mouse.move(box["width"] / 2, box["height"] / 2)
            page.mouse.down()
            page.mouse.move(box["width"] / 2, box["height"] / 2 + 25)
            page.mouse.up()
            expect(c).not_to_have_attribute("data-pitch", "-0.500")
            page.locator("#pointer-toggle").click()
            expect(c).to_have_attribute("data-pointer", "locked")
            page.keyboard.press("KeyL")
            expect(c).to_have_attribute("data-pointer", "free")
            page.keyboard.press("KeyR")
            expect(page.locator("#move-mode")).to_have_text("EN TIERRA", timeout=20_000)
            position = tuple(start_at(axis) for axis in "xyz")
            until(lambda: int(c.get_attribute("data-chunks")) >= 6, "No se cargó el entorno", timeout=25)
            until(lambda: int(c.get_attribute("data-triangles")) > 2000, "No se renderizó el terreno")

            page.keyboard.press("Space")
            until(lambda: start_at("y") > position[1]+.32, "No saltó")
            until(lambda: abs(start_at("y")-position[1]) < .03, "No aterrizó")
            for direction in ("ArrowUp","ArrowLeft","ArrowDown","ArrowRight"):
                page.keyboard.down(direction)
                sleep(.4)
                page.keyboard.up(direction)
                if math.hypot(start_at("x")-position[0],start_at("z")-position[2]) > .45:
                    break
            else:
                raise AssertionError("La cápsula no se movió al caminar")

            page.keyboard.press("KeyV")
            expect(c).to_have_attribute("data-camera","first")
            page.keyboard.press("KeyV")
            expect(c).to_have_attribute("data-camera","third")
            page.keyboard.press("KeyF")
            expect(page.locator("#move-mode")).to_have_text("VUELO")
            y = start_at("y")
            page.keyboard.down("Space")
            try:
                until(lambda: start_at("y") > y+6, "No ascendió en vuelo")
            finally:
                page.keyboard.up("Space")
            if screenshot:
                until(lambda: int(c.get_attribute("data-chunks")) >= 16, "No se completó el paisaje", timeout=35)
                screenshot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot))
            y = start_at("y")
            page.keyboard.down("Shift")
            try:
                until(lambda: start_at("y") < y-1.5, "No descendió en vuelo")
            finally:
                page.keyboard.up("Shift")
            # Gain clearance before testing horizontal flight: right after a
            # descent the nearby cliff can legitimately block the capsule.
            page.keyboard.down("Space")
            try:
                until(lambda: start_at("y") > position[1]+18, "No ganó altura sobre el relieve", timeout=25)
            finally:
                page.keyboard.up("Space")
            x, z = start_at("x"), start_at("z")
            page.keyboard.down("ArrowRight")
            try:
                until(lambda: math.hypot(start_at("x")-x,start_at("z")-z) > 1,
                      "No se desplazó en vuelo")
            finally:
                page.keyboard.up("ArrowRight")
            page.keyboard.press("KeyR")
            expect(page.locator("#move-mode")).to_have_text("EN TIERRA")
            until(lambda: math.hypot(start_at("x")-position[0],start_at("z")-position[2]) < .02, "No volvió al inicio")
            # Dispatch both events in one task: software-rendered CI can take
            # more than the real double-tap window between two CDP round trips.
            page.evaluate("""() => {
                const c=document.querySelector("#game");
                for (const type of ["keydown","keyup","keydown","keyup"]) {
                    c.dispatchEvent(new KeyboardEvent(type, {code:"Space",bubbles:true,cancelable:true}));
                }
            }""")
            expect(page.locator("#move-mode")).to_have_text("VUELO")
            page.keyboard.press("KeyR")
            page.keyboard.press("Escape")
            if c.get_attribute("data-pointer") is not None:
                expect(c).to_have_attribute("data-pointer","free")
            page.locator("#back-atlas").click()
            expect(page.locator("#seed")).to_have_value("42")
            expect(page.locator("#open-3d")).to_have_attribute("href", "/3d?seed=42&x=-17&z=16")
            assert not errors, errors
            print("WebGL 2: enlace 2D/3D, chunks, caminar, saltar, dos cámaras, vuelo, bajar y volver: OK")
        finally:
            browser.close()
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--executable", default=os.environ.get("WORLDLAB_CHROMIUM"))
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    run(args.executable,args.screenshot)
