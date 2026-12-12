"""Check the editorial landing, responsive cover and both embedded viewers."""
from argparse import ArgumentParser
import os
from pathlib import Path
import re
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from worldlab.reference import default_climate, default_jar
from worldlab.server import LabHTTPServer
from worldlab.service import Lab


def run(chromium, screenshot):
    with LabHTTPServer(Lab(default_jar(), default_climate()), 0) as server, sync_playwright() as pw:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch(executable_path=chromium, headless=True,
                                     args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        try:
            page = browser.new_page(viewport={"width": 959, "height": 542}, reduced_motion="reduce")
            page.goto(server.url)
            expect(page.get_by_role("heading", level=1)).to_have_text(
                "Reprogramming Minecraft World Procedural Generation")
            expect(page.locator(".byline")).to_have_text("César Perales")
            expect(page.locator(".site-footer")).to_contain_text("César Aarón Perales Rosales")
            expect(page.locator(".cover-block").first).to_have_css("background-color", "rgb(122, 194, 42)")
            expect(page.locator(".cover-pixels svg")).to_have_count(0)
            assert page.locator(".cover-block").evaluate_all(
                "blocks => blocks.every(block => block.tagName === 'DIV' && !block.getAnimations().length)")
            for selector, minimum in [(".cover-nav", 16), (".byline", 18)]:
                assert page.locator(selector).evaluate("el => parseFloat(getComputedStyle(el).fontSize)") >= minimum
            assert page.locator(".cover-art").evaluate("(img) => img.decode().then(() => img.naturalWidth)") == 512
            assert abs(page.locator(".cover").bounding_box()["height"] - 542) <= 1
            if screenshot:
                screenshot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot))

            for width, height in [(320, 640), (390, 844), (640, 370), (768, 1024), (823, 890), (1024, 768), (1440, 900)]:
                page.set_viewport_size({"width": width, "height": height})
                assert page.evaluate("""() => {
                    const width = document.documentElement.clientWidth;
                    const nav = [...document.querySelectorAll(".cover-nav a")].map(a => a.getBoundingClientRect());
                    const title = document.querySelector(".cover h1").getBoundingClientRect();
                    const art = document.querySelector(".cover-art").getBoundingClientRect();
                    return document.documentElement.scrollWidth === width &&
                        nav.every(rect => rect.left >= 0 && rect.right <= width && rect.height >= 44) &&
                        (title.right <= art.left || title.bottom <= art.top);
                }"""), (width, height)
            page.set_viewport_size({"width": 959, "height": 542})

            page.get_by_role("link", name="Explicación", exact=True).click()
            expect(page).to_have_url(re.compile(r"#explicacion$"))
            expect(page.locator(".chapters details[open]")).to_have_count(1)
            page.get_by_role("link", name="Implementación", exact=True).click()
            expect(page).to_have_url(re.compile(r"#implementacion$"))
            guide = page.locator("#implementacion")
            expect(guide.locator("ol").first).to_be_visible()
            expect(page.locator(".chapters details")).to_have_count(6)
            page.locator(".chapters details").evaluate_all("items => items.forEach(item => item.open = true)")
            figures = page.locator(".tech-figure img")
            expect(figures).to_have_count(6)
            assert figures.evaluate_all("""async images => {
                await Promise.all(images.map(image => { image.loading = "eager"; return image.decode(); }));
                return images.every(image => image.naturalWidth === 600);
            }""")
            assert page.locator("#densidad img").evaluate("""async image => {
                const canvas = document.createElement("canvas");
                const ctx = canvas.getContext("2d");
                ctx.drawImage(image, 0, 0);
                const pixel = [...ctx.getImageData(100, 70, 1, 1).data];
                return pixel.join(",") !== "249,250,246,255";
            }"""), "No se dibujó el raster dentro del SVG"
            page.set_viewport_size({"width": 320, "height": 650})
            assert page.evaluate("document.documentElement.scrollWidth === document.documentElement.clientWidth")
            page.set_viewport_size({"width": 959, "height": 542})

            page.get_by_role("link", name="Demo", exact=True).click()
            expect(page.locator("#demo-2d")).to_be_visible()
            assert page.locator("#demo-3d").get_attribute("src") is None
            atlas = page.frame_locator("#demo-2d")
            expect(atlas.get_by_role("heading", level=1)).to_have_text("Atlas de generación")
            expect(atlas.locator("html")).to_have_attribute("data-tiles", re.compile(r"^[1-9]\d*$"), timeout=25000)
            atlas.locator("#layer").select_option("density")
            expect(atlas.locator("#level")).to_be_visible()
            expect(atlas.locator("#legend")).to_contain_text("Sólido")
            for axis in ["Width", "Height"]:
                assert atlas.locator("html").evaluate(f"el => el.scroll{axis} === el.client{axis}")
            for dimension in ("2D", "3D"):
                expect(page.get_by_role("link", name=f"Abrir demo {dimension} en una pestaña nueva")).to_have_attribute(
                    "target", "_blank")
            page.get_by_role("button", name="Explorador 3D").click()
            expect(page).to_have_url(re.compile(r"#demo$"))
            expect(page.locator("#demo-2d")).to_be_hidden()
            explorer = page.frame_locator("#demo-3d")
            expect(explorer.locator("#game")).to_have_attribute("data-ready", "true", timeout=30_000)
            assert explorer.locator("html").evaluate("el => el.scrollHeight === el.clientHeight && crossOriginIsolated")
            explorer.locator("#enter-game").click()
            expect(explorer.locator("#game")).to_have_attribute("data-pointer", "free")
            explorer.locator("#game").press("KeyP")
            expect(explorer.locator("#trace-view")).to_have_attribute("data-shared", "true", timeout=20000)
            page.get_by_role("button", name="Atlas 2D").click()
            expect(atlas.locator("#layer")).to_have_value("density")

            mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
            mobile.goto(server.url)
            expect(mobile.locator(".cover-art")).to_be_visible()
            assert mobile.evaluate("document.documentElement.scrollWidth") <= 390
            expect(mobile.get_by_role("navigation", name="Secciones del proyecto")).to_be_visible()
            assert mobile.locator(".cover-block").evaluate_all("""blocks => blocks.length > 20 && blocks.every(block => {
                const loop = block.getAnimations().find(anim => anim.effect.getTiming().iterations === Infinity);
                if (!loop) return false;
                const {delay, duration} = loop.effect.getTiming();
                loop.pause();
                loop.currentTime = delay + duration * .08;
                const early = Number(getComputedStyle(block).opacity);
                loop.currentTime = delay + duration * .16;
                const later = Number(getComputedStyle(block).opacity);
                return Math.abs(later - early) > .1;
            })""")
            mobile.goto(server.url + "/atlas")
            mobile.locator("#atlas-options").click()
            expect(mobile.locator("#seed")).to_be_visible()
            assert mobile.evaluate("document.scrollingElement.scrollHeight === innerHeight")
            mobile.goto(server.url + "/3d?seed=42&x=-17&z=16")
            mobile.locator("#enter-game").click(timeout=30_000)
            expect(mobile.get_by_role("button", name="Avanzar")).to_be_visible()
            mobile.locator("#world-controls summary").click()
            mobile.locator("#flight").click()
            mobile.locator("#world-controls summary").click()
            climb = mobile.get_by_role("button", name="Saltar o subir").bounding_box()
            game = mobile.locator("#game")
            start_y = float(game.get_attribute("data-y"))
            mobile.mouse.move(climb["x"] + climb["width"]/2, climb["y"] + climb["height"]/2)
            mobile.mouse.down()
            try:
                mobile.wait_for_function("y => Number(document.querySelector('#game').dataset.y) > y + 1",
                                         arg=start_y, timeout=10000)
            finally:
                mobile.mouse.up()
            print("Portada responsive, capas, atlas sin scroll, 3D con CPU y vuelo táctil: OK")
        finally:
            browser.close()
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--executable", default=os.environ.get("WORLDLAB_CHROMIUM"))
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    run(args.executable, args.screenshot)
