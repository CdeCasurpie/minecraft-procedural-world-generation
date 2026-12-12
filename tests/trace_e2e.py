"""Validate the CPU renderer and WebGL switch using a real browser."""
from argparse import ArgumentParser
import io
import os
from pathlib import Path
from threading import Thread

from PIL import Image
from playwright.sync_api import sync_playwright, expect

from sandbox_e2e import until
from worldlab.reference import default_climate, default_jar
from worldlab.server import LabHTTPServer
from worldlab.service import Lab


def run(executable, screenshot):
    lab = Lab(default_jar(), default_climate())
    with LabHTTPServer(lab, 0) as server, sync_playwright() as pw:
        worker = Thread(target=server.serve_forever,daemon=True)
        worker.start()
        browser = pw.chromium.launch(executable_path=executable,headless=True,
                                     args=["--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width":1120,"height":780})
        page.set_default_timeout(25000)
        errors = []
        page.on("pageerror",lambda e: errors.append(str(e)))
        try:
            page.goto(server.url+"/3d?seed=42&x=-17&z=16")
            game, trace, switch = [page.locator("#"+i) for i in ("game","trace-view","render-mode")]
            expect(game).to_have_attribute("data-ready","true")
            expect(switch).to_have_attribute("aria-pressed","false")
            page.locator("#enter-game").click()
            expect(page.locator("#move-mode")).to_have_text("EN TIERRA")
            page.keyboard.press("KeyF")
            expect(page.locator("#move-mode")).to_have_text("VUELO")
            y=float(game.get_attribute("data-y"))
            page.keyboard.down("Space")
            try:
                until(lambda:float(game.get_attribute("data-y"))>y+7,"No ascendió en WebGL")
            finally:
                page.keyboard.up("Space")
            page.keyboard.press("KeyP")
            expect(switch).to_have_attribute("aria-pressed","true")
            expect(trace).to_be_visible()
            expect(trace).to_have_attribute("data-shared","true")
            logical=page.evaluate("navigator.hardwareConcurrency")
            expect(trace).to_have_attribute("data-workers",str(min(12,max(1,logical-1))))
            until(lambda:int(game.get_attribute("data-chunks") or 0)>=49,"No cargó el paisaje",timeout=55)
            expect(trace).to_have_attribute("data-spp","12",timeout=25000)
            assert float(game.get_attribute("data-y"))>y+7
            assert trace.get_attribute("width")=="160"
            assert 36<=int(trace.get_attribute("height"))<=112
            raw=trace.screenshot()
            image=Image.open(io.BytesIO(raw)).convert("RGB")
            assert len(image.getcolors(maxcolors=1_000_000))>100, "Imagen sin terreno o sin iluminación"
            if screenshot:
                screenshot.parent.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(screenshot))
            ms=float(trace.get_attribute("data-ms"))
            page.keyboard.press("Escape")
            page.locator("#world-controls summary").click()
            width,bounces=page.locator("#trace-width"),page.locator("#trace-bounces")
            width.press("Home")
            expect(width).to_have_value("64")
            width.press("ArrowRight")
            expect(trace).to_have_attribute("width","80")
            bounces.press("End")
            expect(bounces).to_have_value("6")
            expect(trace).to_have_attribute("data-bounces","6")
            bounces.press("Home")
            expect(trace).to_have_attribute("data-bounces","0")
            page.evaluate("""() => {
                for (const [id,value] of [["trace-width",160],["trace-bounces",2]]) {
                    const element=document.getElementById(id);
                    element.value=value;
                    element.dispatchEvent(new Event("input",{bubbles:true}));
                }
                document.getElementById("game").focus();
            }""")
            expect(trace).to_have_attribute("data-bounces","2")
            y=float(game.get_attribute("data-y"))
            page.keyboard.down("Space")
            try:
                expect(trace).to_have_attribute("data-spp","1")
                assert 48<=int(trace.get_attribute("width"))<=160
                until(lambda:float(game.get_attribute("data-y"))>y+.85,"Se bloquearon los controles")
                moving_ms=float(trace.get_attribute("data-ms"))
            finally:
                page.keyboard.up("Space")
            y=float(game.get_attribute("data-y"))
            page.keyboard.press("KeyP")
            expect(switch).to_have_attribute("aria-pressed","false")
            expect(trace).to_be_hidden()
            assert float(game.get_attribute("data-y"))>=y-.2
            assert not errors,errors
            print(f"CPU/WebGL: {logical} lógicos, convergencia, sliders, controles y vuelta al viewport OK; "
                  f"muestra quieta {ms:.1f} ms, en marcha {moving_ms:.1f} ms")
            browser.close()
            browser = pw.chromium.launch(executable_path=executable,headless=True,args=["--disable-webgl"])
            fallback = browser.new_page(viewport={"width":800,"height":600})
            fallback.goto(server.url+"/3d?seed=42&x=-17&z=16")
            expect(fallback.locator("#render-mode")).to_be_disabled()
            expect(fallback.locator("#render-mode")).to_have_attribute("aria-pressed","true",timeout=25000)
            until(lambda:float(fallback.locator("#trace-view").get_attribute("data-ms") or 0)>0,
                  "No arrancó sin WebGL",timeout=30)
            print("CPU sin WebGL: el worker dibujó un fotograma con WebGL desactivado")
            transfer=browser.new_page(viewport={"width":800,"height":600})
            def strip_isolation(route):
                response=route.fetch()
                headers={k:v for k,v in response.headers.items()
                         if k not in ("cross-origin-opener-policy","cross-origin-embedder-policy")}
                route.fulfill(response=response,headers=headers)
            transfer.route("**/3d?*",strip_isolation)
            transfer.goto(server.url+"/3d?seed=42&x=-17&z=16&workers=2")
            expect(transfer.locator("#trace-view")).to_have_attribute("data-shared","false",timeout=20000)
            until(lambda:float(transfer.locator("#trace-view").get_attribute("data-ms") or 0)>0,
                  "No se compuso el frame con buffers transferibles",timeout=20)
            print("CPU sin memoria compartida: el pool dibujó con buffers transferibles")
        finally:
            browser.close()
            server.shutdown()
            worker.join()


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--executable",default=os.environ.get("WORLDLAB_CHROMIUM"))
    parser.add_argument("--screenshot",type=Path)
    args=parser.parse_args()
    run(args.executable,args.screenshot)
