"""Compare the same stationary path-traced view with one worker and the CPU pool."""
from argparse import ArgumentParser
import json
import os
from statistics import median
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from worldlab.reference import default_climate, default_jar
from worldlab.server import LabHTTPServer
from worldlab.service import Lab


def measure(page, server, limit):
    page.goto(server.url+f"/3d?seed=42&x=-17&z=16&renderer=cpu&workers={limit}")
    game,trace=page.locator("#game"),page.locator("#trace-view")
    expect(game).to_have_attribute("data-chunks","25",timeout=50_000)
    expect(trace).to_have_attribute("data-spp","12",timeout=25_000)
    return page.evaluate("""async () => {
      const canvas=document.querySelector("#trace-view"), slider=document.querySelector("#trace-width");
      const data={workers:Number(canvas.dataset.workers), hardwareConcurrency:navigator.hardwareConcurrency,
                  shared:canvas.dataset.shared==="true", frames:[]};
      const measurement=new Promise((resolve,reject)=>{
        const error=setTimeout(()=>{watch.disconnect();reject(Error("No se completaron las muestras"));},20000);
        const watch=new MutationObserver(()=>{
          if (canvas.width!==256) return;
          const spp=Number(canvas.dataset.spp);
          if (data.frames.at(-1)?.spp===spp) return;
          data.frames.push({spp,ms:Number(canvas.dataset.latency)});
          if(spp===12){clearTimeout(error);watch.disconnect();resolve();}
        });
        watch.observe(canvas,{attributes:true,attributeFilter:["data-spp","data-latency"]});
      });
      slider.value=256;
      slider.dispatchEvent(new Event("input",{bubbles:true}));
      await measurement;
      const raw=canvas.getContext("2d").getImageData(0,0,canvas.width,canvas.height).data;
      const hash=await crypto.subtle.digest("SHA-256",raw);
      data.sha256=Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,"0")).join("");
      data.size=[canvas.width,canvas.height];
      return data;
    }""")


def run(chromium):
    with LabHTTPServer(Lab(default_jar(),default_climate()),0) as server, sync_playwright() as pw:
        t=Thread(target=server.serve_forever,daemon=True)
        t.start()
        browser=pw.chromium.launch(executable_path=chromium,headless=True,args=["--disable-webgl"])
        try:
            first=browser.new_page(viewport={"width":1120,"height":780})
            serial=measure(first,server,1)
            first.close()
            second=browser.new_page(viewport={"width":1120,"height":780})
            parallel=measure(second,server,0)
            assert serial["sha256"]==parallel["sha256"], "El pool alteró el resultado"
            for sample in (serial,parallel):
                sample["median_ms"]=round(median(f["ms"] for f in sample["frames"] if f["spp"]>1),2)
            return {"single":serial,"parallel":parallel,
                    "speedup":round(serial["median_ms"]/parallel["median_ms"],2)}
        finally:
            browser.close()
            server.shutdown()
            t.join()


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--executable",default=os.environ.get("WORLDLAB_CHROMIUM"))
    args=cli.parse_args()
    print(json.dumps(run(args.executable),indent=2))
