/* Same Response contract as fetch(), backed by a Python worker on Pages. */
let channel, active, sequence = 0;
const waiting = [];

function fail(error) {
  const jobs = waiting.splice(0);
  if (active) jobs.push(active);
  active = null;
  for (const job of jobs) job.reject(error);
}

function connect() {
  const url = new URL("./web-engine.js", import.meta.url);
  let worker;
  if (typeof SharedWorker !== "undefined") {
    try { worker = new SharedWorker(url, {name: "worldlab-python"}); } catch { /* fall back */ }
  }
  worker ??= new Worker(url);
  const port = worker.port || worker;
  worker.addEventListener("error", () => {
    port.close?.();
    worker.terminate?.();
    channel = null;
    fail(new Error("No se pudo iniciar el motor Python del navegador."));
  });
  port.onmessage = ({data}) => {
    if (active?.id !== data.id) return;
    const job = active;
    active = null;
    if (data.error) {
      job.resolve(new Response(JSON.stringify({error: data.error}), {
        status: 400, headers: {"Content-Type": "application/json"},
      }));
    } else {
      job.resolve(new Response(data.body, {headers: {"Content-Type": data.mime}}));
    }
    pump();
  };
  return port;
}

function pump() {
  if (active || !waiting.length) return;
  try {
    channel ??= connect();
    active = waiting.shift();
    channel.postMessage({id: active.id, path: active.path, query: active.query});
  } catch (error) {
    fail(error);
  }
}

export function fetchWorld(path, options = {}) {
  const url = new URL(path, location.href);
  const query = JSON.stringify(Object.fromEntries(url.searchParams));
  const {signal} = options;
  return new Promise((resolve, reject) => {
    signal?.throwIfAborted();
    const onAbort = () => {
      const index = waiting.indexOf(job);
      if (index >= 0) waiting.splice(index, 1);
      reject(signal.reason);
    };
    const done = (callback) => (result) => {
      signal?.removeEventListener("abort", onAbort);
      callback(result);
    };
    const job = {id: ++sequence, path: url.pathname.split("/").at(-1), query,
      resolve: done(resolve), reject: done(reject)};
    signal?.addEventListener("abort", onAbort, {once: true});
    if (["point", "cut", "metrics", "refresh"].includes(job.path)) waiting.unshift(job);
    else waiting.push(job);
    pump();
  });
}
