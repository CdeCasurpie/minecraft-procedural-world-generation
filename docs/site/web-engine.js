/* Classic Worker / SharedWorker entry point for the static edition. */
const runtime = "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/";
const archive = "https://piston-data.mojang.com/v1/objects/e877b6a07acd633fb3bb475002175cec036e7b87/client.jar";
let engine;

async function boot() {
  importScripts(runtime + "pyodide.js");
  const python = await loadPyodide({indexURL: runtime});
  const files = async (url) => {
    const response = await fetch(url, {credentials: "omit"});
    if (!response.ok) throw new Error(`No se pudo descargar ${url} (${response.status}).`);
    return new Uint8Array(await response.arrayBuffer());
  };
  const [jar, sources] = await Promise.all([
    files(archive), files(new URL("./worldlab.zip", location.href)),
    python.loadPackage(["numpy", "pillow"]),
  ]);
  python.unpackArchive(sources, "zip");
  python.FS.writeFile("/client.jar", jar);
  python.runPython(`
from worldlab.browser import dispatch, open_browser
lab = open_browser("/client.jar")
def handle(path, query):
    return dispatch(lab, path, query)
`);
  return python.globals.get("handle");
}

function connect(port) {
  port.onmessage = async ({data: {id, path, query}}) => {
    try {
      engine ??= boot().catch(error => { engine = undefined; throw error; });
      const handle = await engine;
      const result = handle(path, query);
      try {
        const [mime, body] = result.toJs({create_pyproxies: false});
        port.postMessage({id, mime, body}, [body.buffer]);
      } finally {
        result.destroy();
      }
    } catch (error) {
      // Python's ValueError is used for invalid input; don't leak a traceback to the UI.
      const details = String(error.message || error).trim().split("\n").at(-1);
      port.postMessage({id, error: details.replace(/^ValueError:\s*/, "")});
    }
  };
}

if ("onconnect" in self) self.onconnect = ({ports}) => connect(ports[0]);
else connect(self);
