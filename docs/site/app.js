import {fetchWorld} from "./web-client.mjs";
"use strict";

const $ = (id) => document.getElementById(id);
const LIMIT = 30_000_000;
const fields = ["temperature", "vegetation", "continents", "erosion", "depth", "ridges"];
const layers = ["height", "surface", "biome", "density", ...fields, "peaks"];
const names = {
  temperature: "Temperatura", vegetation: "Humedad", continents: "Continentalidad", erosion: "Erosión",
  depth: "Profundidad", ridges: "Rareza", biome: "Bioma", height: "Altura"
};
const statusNames = {
  PRESENT: "Disponible", MISSING: "No guardado", INCOMPLETE: "Incompleto",
  UNSUPPORTED: "No compatible", CORRUPT: "Dañado", UNAVAILABLE: "Sin datos"
};
const state = {
  info: null, x: 0, z: 0, scale: 3, seed: "42", mode: "predicted",
  panes: [], selected: null, cursor: null, wanted: new Map(), tiles: new Map(), failed: new Set(),
  running: new Map(), drawFrame: 0, inspectToken: 0
};

async function request(url, options) {
  const response = await fetchWorld(url, options);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return response;
}

function err(text) {
  $("map-error").hidden = !text;
  $("map-error").textContent = text;
  $("retry").hidden = !text;
}

function clamp(n, lo, hi) { return Math.min(hi, Math.max(lo, n)); }
function block(n) { return clamp(Math.floor(n), -LIMIT, LIMIT - 1); }
function level() { return clamp(Math.trunc(Number($("level").value) || 0), -64, 319); }

function query(mode, fields = {}) {
  return new URLSearchParams({
    mode, seed: state.seed, stage: $("stage").value, y: String(level()),
    heightmap: $("heightmap").value, ...fields
  }).toString();
}

function choices() {
  const mode = state.mode;
  const obs = mode === "observed";
  const info = state.info;
  for (const key of ["predicted", "observed", "compare"]) {
    $(key).setAttribute("aria-pressed", mode === key ? "true" : "false");
    $(key).disabled = (key !== "observed" && !info.jar) || (key !== "predicted" && !info.snapshot);
  }
  $("seed-row").hidden = obs;
  $("stage-row").hidden = obs;
  $("layer").disabled = mode === "compare";
  for (const option of $("layer").options) {
    option.disabled = (obs && !["height", "surface", "biome"].includes(option.value)) ||
                      (!obs && !info.climate && option.value === "biome");
  }
  if ($("layer").selectedOptions[0].disabled || mode === "compare") $("layer").value = "height";
  for (const opt of $("heightmap").options) opt.disabled = !obs && opt.value.startsWith("MOTION_");
  if ($("heightmap").selectedOptions[0].disabled) $("heightmap").value = "OCEAN_FLOOR";
  $("cut-kind").options[1].disabled = obs;
  if (obs) $("cut-kind").value = "blocks";
  $("refresh").hidden = mode === "predicted" || !info.snapshot;
  $("metrics").hidden = mode !== "compare";
  const origin = !info.snapshot ? "" : info.snapshot.synthetic ? "Demo sintética"
    : info.snapshot.reference ? "Columnas base Java 26.3" : "Copia de Minecraft";
  $("source-note").textContent = mode === "predicted"
    ? "Predicción por semilla. No incluye estructuras, decoración ni acuíferos vanilla."
    : mode === "observed"
      ? `${origin} · revisión ${info.snapshot.revision}. No lee cambios que siguen en memoria.`
      : `Python menos captura (${origin}). Alinea semilla y preset por tu cuenta; las etapas no son equivalentes.`;
  if (mode !== "predicted" && info.snapshot.loaded) {
    const t = document.createElement("span");
    t.textContent = ` Importada ${new Date(info.snapshot.loaded).toLocaleTimeString()}.`;
    $("source-note").append(t);
  }
  $("layer-note").textContent = !info.climate && !obs
    ? "Ejecuta worldlab prepare y recarga para habilitar los biomas."
    : ({
      relief: "Grafo de relieve 3D antes de aplicar la composición de cuevas.",
      density: "Densidad final: d > 0 indica sólido antes de otras reglas.",
      material: "Paleta didáctica: no reproduce las reglas vanilla de color y materiales."
    }[$("stage").value]);
  if (info.previewBiomes && !obs && $("layer").value === "biome") {
    $("layer-note").textContent = "Biomas orientativos a partir de los campos climáticos; no son la clasificación oficial.";
  }
  if (obs) $("layer-note").textContent = "El bioma se muestra por celda 4×4×4; la altura indica la primera Y libre del índice elegido.";
  legend();
}

function legend() {
  const kind = $("layer").value;
  const compare = state.mode === "compare";
  $("level-row").hidden = compare || kind === "height" || kind === "surface";
  $("heightmap-row").hidden = !compare && kind !== "height" && kind !== "surface";
  document.querySelector(".layer-picker label").textContent = compare ? "Comparación de alturas" : "Capa";
  $("layer").hidden = compare;
  const target = $("legend");
  target.replaceChildren();
  const text = (value) => {
    const span = document.createElement("span");
    span.textContent = value;
    target.append(span);
  };
  const key = (color, label) => {
    const span = document.createElement("span");
    span.className = `map-key key-${color}`;
    span.textContent = label;
    target.append(span);
  };
  if (compare) {
    text("Δ Python − captura");
    key("minus", "−24"); key("zero", "0"); key("plus", "+24 bloques"); key("missing", "No comparable");
  } else if (kind === "height") {
    text("Altura (Y)");
    key("sea", "<63"); key("land", "63"); key("upland", "90"); key("hill", "128"); key("peak", "319");
    key("missing", "Sin datos");
  } else if (kind === "surface") {
    key("grass", "Pasto"); key("stone", "Piedra"); key("water", "Agua"); key("sand", "Arena");
    text("Clic para identificar");
  } else if (kind === "biome") {
    key("plains", "Llanura"); key("forest", "Bosque"); key("ocean", "Océano"); key("desert", "Desierto");
    text("Ejemplos · celda 4×4×4");
  } else {
    key("negative", kind === "density" ? "Vacío · d < 0" : "Negativo");
    key("neutral", "0");
    key("positive", kind === "density" ? "Sólido · d > 0" : "Positivo");
  }
}

function bounds(canvas) {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  return {w, h, x: state.x - w / state.scale / 2, z: state.z - h / state.scale / 2};
}

function toWorld(canvas, e) {
  const box = canvas.getBoundingClientRect(), b = bounds(canvas);
  return [b.x + (e.clientX - box.left) / state.scale, b.z + (e.clientY - box.top) / state.scale];
}

let observer = null;
function pane(mode, label, forcedLayer = null) {
  const container = document.createElement("section");
  container.className = "pane";
  const title = document.createElement("h2");
  title.textContent = label;
  title.className = "pane-name";
  const north = document.createElement("span");
  north.className = "pane-north";
  north.textContent = "N ↑";
  north.title = "Norte (−Z)";
  const canvas = document.createElement("canvas");
  canvas.tabIndex = 0;
  canvas.setAttribute("aria-label", `${label}. Flechas para mover; Enter para inspeccionar el centro.`);
  container.append(title, north, canvas);
  $("maps").append(container);
  let drag = null;
  canvas.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    drag = {x: e.clientX, z: e.clientY, worldX: state.x, worldZ: state.z, id: e.pointerId, moved: false};
    canvas.setPointerCapture(drag.id);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (drag && e.pointerId === drag.id) {
      const dx = e.clientX - drag.x, dz = e.clientY - drag.z;
      if (drag.moved || Math.abs(dx) + Math.abs(dz) > 4) {
        drag.moved = true;
        canvas.classList.add("dragging");
        setCenter(drag.worldX - dx / state.scale, drag.worldZ - dz / state.scale);
        updateSoon();
      }
    }
    const [x, z] = toWorld(canvas, e);
    state.cursor = [block(x), block(z)];
    $("cursor").textContent = `X ${state.cursor[0]} · Z ${state.cursor[1]} · chunk ${Math.floor(state.cursor[0]/16)}, ${Math.floor(state.cursor[1]/16)}`;
  });
  canvas.addEventListener("pointerup", (e) => {
    if (!(drag && drag.id === e.pointerId)) return;
    if (!drag.moved) inspectAt(...toWorld(canvas, e));
    drag = null;
    canvas.classList.remove("dragging");
  });
  canvas.addEventListener("lostpointercapture", () => {
    drag = null;
    canvas.classList.remove("dragging");
  });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const previous = state.scale, [x, z] = toWorld(canvas, e);
    zoom(Math.exp(clamp(-e.deltaY * .0015, -.45, .45)), false);
    setCenter(x - (x - state.x) * previous / state.scale, z - (z - state.z) * previous / state.scale);
    updateSoon();
  }, {passive: false});
  canvas.addEventListener("keydown", (e) => {
    const delta = Math.max(4, 40 / state.scale);
    const t = {ArrowLeft: [-delta, 0], ArrowRight: [delta, 0], ArrowUp: [0, -delta], ArrowDown: [0, delta]}[e.key];
    if (t) {
      e.preventDefault();
      setCenter(state.x + t[0], state.z + t[1]);
      updateSoon();
    } else if (e.key === "Enter") inspectAt(state.x, state.z);
  });
  observer.observe(canvas);
  return {mode, canvas, forcedLayer, wants: []};
}

function layout() {
  observer?.disconnect();
  observer = new ResizeObserver(updateSoon);
  $("maps").replaceChildren();
  state.panes = state.mode === "compare"
    ? [pane("predicted", "01 · Predicción Python", "height"), pane("observed", "02 · Captura", "height"),
      pane("compare", "03 · Diferencia en bloques", "delta")]
    : [pane(state.mode, state.mode === "observed" ? "Captura" : "Predicción")];
}

function setCenter(x, z) {
  state.x = clamp(x, -LIMIT, LIMIT-1);
  state.z = clamp(z, -LIMIT, LIMIT-1);
  $("jump-x").value = Math.round(state.x);
  $("jump-z").value = Math.round(state.z);
  update3DLink();
}

function update3DLink() {
  const [x, z] = state.selected || [block(state.x), block(state.z)];
  const link = $("open-3d");
  link.href = "3d.html?" + new URLSearchParams({seed: state.seed, x, z});
  link.hidden = !state.info?.jar;
}

function zoom(factor, redraw = true) {
  state.scale = clamp(state.scale * factor, .12, 32);
  if (redraw) updateSoon();
}

function wantedTiles(pane, step, stagePriority, samples = 16) {
  const b = bounds(pane.canvas);
  const tile = samples * step, wanted = [];
  const x0 = Math.floor(b.x / tile) * tile, z0 = Math.floor(b.z / tile) * tile;
  const k = pane.forcedLayer || $("layer").value;
  for (let z = z0; z <= b.z + b.h/state.scale; z += tile) {
    for (let x = x0; x <= b.x + b.w/state.scale; x += tile) {
      if (x < -LIMIT || z < -LIMIT || x + (samples-1)*step >= LIMIT || z + (samples-1)*step >= LIMIT) continue;
      const params = {x, z, step, size: samples, layer: k};
      const url = "/api/tile?" + query(pane.mode, params);
      // Capture revision is a client cache hint; the server keeps its own per-region signatures.
      const key = `${url}#${pane.mode === "predicted" ? "-" : state.info.snapshot.revision}`;
      const priority = stagePriority + Math.hypot(x + tile/2 - state.x, z + tile/2 - state.z) / tile;
      wanted.push({x, z, size: tile, url, key, priority, k, step});
    }
  }
  return wanted.sort((a, b) => a.priority - b.priority).slice(0, 60);
}

function updateSoon() {
  if (!state.info || state.drawFrame) return;
  state.drawFrame = requestAnimationFrame(() => {
    state.drawFrame = 0;
    const step = clamp(2 ** Math.ceil(Math.log2(9 / state.scale)), 1, 64);
    $("lod").textContent = `${step} bloque${step > 1 ? "s" : ""} / celda`;
    const wanted = new Map();
    for (const p of state.panes) {
      const roughStep = Math.min(64, step * 2);
      const rough = step === roughStep || p.mode === "observed" ? [] : wantedTiles(p, roughStep, 0, 8);
      const fine = wantedTiles(p, step, rough.length ? 2.5 : 0);
      p.wants = [...rough, ...fine];
      for (const tile of p.wants) wanted.set(tile.key, tile);
    }
    state.wanted = wanted;
    for (const [key, controller] of state.running) {
      if (!wanted.has(key)) controller.abort();
    }
    paintAll();
    pump();
  });
}

function paintAll() {
  for (const pane of state.panes) paint(pane);
}

function paint({canvas, wants}) {
  const b = bounds(canvas), dpi = Math.min(window.devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(b.w*dpi) || canvas.height !== Math.round(b.h*dpi)) {
    canvas.width = Math.round(b.w*dpi);
    canvas.height = Math.round(b.h*dpi);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpi, 0, 0, dpi, 0, 0);
  ctx.imageSmoothingEnabled = false;
  ctx.fillStyle = "#142131";
  ctx.fillRect(0, 0, b.w, b.h);
  for (const tile of wants) {
    const image = state.tiles.get(tile.key);
    if (!image) continue;
    const x = Math.round((tile.x - b.x) * state.scale), z = Math.round((tile.z - b.z) * state.scale);
    const dx = Math.round((tile.x + tile.size - b.x) * state.scale) - x;
    const dz = Math.round((tile.z + tile.size - b.z) * state.scale) - z;
    ctx.drawImage(image, x, z, dx, dz);
  }
  if ($("chunks").checked && state.scale >= 1) {
    ctx.strokeStyle = "#172a3cb0";
    ctx.beginPath();
    for (let x = Math.ceil(b.x/16)*16; (x-b.x)*state.scale < b.w; x += 16) {
      ctx.moveTo((x-b.x)*state.scale, 0); ctx.lineTo((x-b.x)*state.scale, b.h);
    }
    for (let z = Math.ceil(b.z/16)*16; (z-b.z)*state.scale < b.h; z += 16) {
      ctx.moveTo(0, (z-b.z)*state.scale); ctx.lineTo(b.w, (z-b.z)*state.scale);
    }
    ctx.stroke();
  }
  if (state.selected) {
    const [sx, sz] = state.selected;
    const x = (sx+.5-b.x)*state.scale, z = (sz+.5-b.z)*state.scale;
    ctx.strokeStyle = "#e6f577"; ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.setLineDash([5, 4]);
    if ($("cut-axis").value === "x") { ctx.moveTo(0,z); ctx.lineTo(b.w,z); }
    else { ctx.moveTo(x,0); ctx.lineTo(x,b.h); }
    ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = "#e6f577"; ctx.fillRect(x-3, z-3, 6, 6);
    ctx.lineWidth = 1;
  }
}

function pump() {
  const queue = [...state.wanted.values()].filter(t => !state.tiles.has(t.key) &&
    !state.running.has(t.key) && !state.failed.has(t.key)).sort((a, b) => a.priority - b.priority);
  if (!state.running.size && !queue.length) {
    $("status").textContent = state.failed.size ? "Teselas con errores" : state.info.browser ? "● WEB · LISTO" : "● LOCAL · LISTO";
    return;
  }
  $("status").textContent = `Calculando · ${queue.length + state.running.size}`;
  while (state.running.size < 3 && queue.length) {
    const tile = queue.shift(), controller = new AbortController();
    state.running.set(tile.key, controller);
    request(tile.url, {signal: controller.signal}).then(r => r.blob()).then(createImageBitmap)
      .then(image => {
        if (controller.signal.aborted) { image.close(); return; }
        state.tiles.set(tile.key, image);
        if (state.tiles.size > 640) {
          for (const [key, item] of state.tiles) {
            if (!state.wanted.has(key)) { item.close(); state.tiles.delete(key); break; }
          }
        }
        paintAll();
        document.documentElement.dataset.tiles = String(state.tiles.size);
      }).catch(e => {
        if (e.name !== "AbortError" && state.wanted.has(tile.key)) {
          state.failed.add(tile.key); err(e.message);
        }
      }).finally(() => {
        state.running.delete(tile.key);
        pump();
      });
  }
}

function details(obj) {
  const lines = [`X ${obj.x}   Y ${obj.y}   Z ${obj.z}`, `Chunk ${obj.chunk.join(", ")} · local ${obj.local.join(", ")}`,
    `Región ${obj.region.join(", ")} · ${obj.heightmap}`];
  for (const [key, title] of [["predicted", "Predicción"], ["observed", "Captura"]]) {
    const p = obj[key];
    if (!p) continue;
    lines.push("", title + " · " + (statusNames[p.status] || p.status));
    if (p.status !== "PRESENT") { lines.push(p.message); continue; }
    lines.push(`Altura: ${p.height ?? "—"}`, `Bloque: ${p.block ?? "—"}`, `Bioma: ${p.biome ?? "—"}`);
    if (p.density !== undefined) lines.push(`Densidad: ${p.density.toFixed(5)}`);
    if (p.climate) {
      lines.push(...Object.entries(p.climate).map(([k, v]) => `${names[k]}: ${v.toFixed(4)}`));
    }
  }
  return lines.join("\n");
}

let cutURL = "", inspection = null;
async function inspectAt(x, z) {
  [x, z] = [block(x), block(z)];
  state.selected = [x, z];
  update3DLink();
  const token = ++state.inspectToken;
  inspection?.abort();
  inspection = new AbortController();
  const options = {signal: inspection.signal};
  paintAll();
  $("point").textContent = `Consultando X ${x} · Z ${z}…`;
  $("metric-summary").textContent = "";
  $("cut-caption").textContent = "Calculando corte…";
  const axis = $("cut-axis").value;
  const kind = $("cut-kind").value;
  const ymax = ({surface:160, full:319, deep:64})[$("cut-range").value];
  $("cut-top").textContent = ymax;
  $("cut-mid").textContent = Math.floor((ymax-64)/2);
  const cx = axis === "x" ? clamp(x-64, -LIMIT, LIMIT-128) : x;
  const cz = axis === "z" ? clamp(z-64, -LIMIT, LIMIT-128) : z;
  const cutSource = state.mode === "observed" ? "observed" : "predicted";
  const pointUrl = "/api/point?" + query(state.mode, {x, z});
  const cutUrl = "/api/cut?" + query(cutSource, {x:cx, z:cz, width:128, ymin:-64, ymax, axis, cut:kind});
  await Promise.allSettled([
    request(pointUrl, options).then(r => r.json()).then(obj => {
      if (token === state.inspectToken) $("point").textContent = details(obj);
    }).catch(e => { if (e.name !== "AbortError" && token === state.inspectToken) $("point").textContent = e.message; }),
    request(cutUrl, options).then(r => r.blob()).then(blob => {
      if (token !== state.inspectToken) return;
      if (cutURL) URL.revokeObjectURL(cutURL);
      cutURL = URL.createObjectURL(blob);
      $("cut").src = cutURL;
      $("cut").hidden = false;
      $("cut-caption").textContent = `${cutSource === "observed" ? "Captura" : "Predicción"} · `
        + `${axis === "x" ? `Z=${z} fijo · X ${cx}…${cx+127}` : `X=${x} fijo · Z ${cz}…${cz+127}`} · Y −64…${ymax}`;
    }).catch(e => {
      if (e.name !== "AbortError" && token === state.inspectToken) {
        $("cut").hidden = true; $("cut-caption").textContent = e.message;
      }
    })
  ]);
}

function redraw() {
  state.failed.clear(); err(""); choices(); updateSoon();
  if (state.selected) inspectAt(...state.selected);
}

function setMode(mode) {
  if (mode === state.mode) return;
  state.mode = mode;
  if (mode === "observed" && state.info.snapshot) {
    const [x,z] = state.info.snapshot.center;
    setCenter(x, z);
  }
  layout();
  redraw();
}

function parseSeed(text) {
  if (!/^[+-]?\d{1,19}$/.test(text)) throw new Error("Introduce una semilla decimal de 64 bits.");
  const seed = BigInt(text);
  if (seed < -(1n<<63n) || seed >= 1n<<63n) throw new Error("La semilla está fuera del rango I64.");
  return seed.toString();
}

function applySeed() {
  try {
    state.seed = parseSeed($("seed").value.trim());
    $("seed").value = state.seed; update3DLink(); redraw();
  } catch (e) { err(e.message); }
}

async function main() {
  state.info = await request("/api/info").then(r => r.json());
  const params = new URLSearchParams(location.search);
  const settings = $("atlas-options");
  const showSettings = (open) => {
    settings.setAttribute("aria-expanded", String(open));
    settings.textContent = open ? "Cerrar ajustes" : "Ajustes";
  };
  settings.onclick = () => showSettings(settings.getAttribute("aria-expanded") !== "true");
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && settings.getAttribute("aria-expanded") === "true") {
      showSettings(false);
      settings.focus();
    }
  });
  try { state.seed = parseSeed(params.get("seed") ?? state.info.seed); }
  catch { state.seed = state.info.seed; }
  $("seed").value = state.seed;
  if (!state.info.jar) state.mode = "observed";
  const home = state.info.jar ? state.info.center : state.info.snapshot.center;
  const fromQuery = (key, fallback) => {
    const v = params.get(key);
    return v != null && /^-?\d{1,8}$/.test(v) ? block(Number(v)) : fallback;
  };
  setCenter(fromQuery("x",home[0]),fromQuery("z",home[1]));
  if (/^-?\d{1,3}$/.test(params.get("y") || "")) {
    $("level").value = clamp(Number(params.get("y")), -64, 319);
  }
  layout();
  choices();
  updateSoon();
  for (const mode of ["predicted", "observed", "compare"]) $(mode).onclick = () => setMode(mode);
  for (const id of ["layer", "stage", "heightmap", "level"]) $(id).onchange = () => {
    $("level").value = level(); redraw();
  };
  $("seed").onkeydown = (e) => { if (e.key === "Enter") applySeed(); };
  $("apply-seed").onclick = applySeed;
  $("chunks").onchange = paintAll;
  $("retry").onclick = redraw;
  $("in").onclick = () => zoom(1.35);
  $("out").onclick = () => zoom(1/1.35);
  $("jump").onclick = () => {
    const x = block(Number($("jump-x").value) || 0), z = block(Number($("jump-z").value) || 0);
    setCenter(x, z); updateSoon(); inspectAt(x, z);
    if (settings.offsetWidth) { showSettings(false); settings.focus(); }
  };
  for (const id of ["jump-x", "jump-z"]) $(id).onkeydown = (e) => { if (e.key === "Enter") $("jump").click(); };
  for (const id of ["cut-axis", "cut-kind", "cut-range"]) $(id).onchange = () => {
    paintAll(); if (state.selected) inspectAt(...state.selected);
  };
  $("refresh").onclick = async () => {
    $("refresh").disabled = true;
    try {
      const info = await request("/api/refresh", {method:"POST"}).then(r => r.json());
      state.info = {...state.info, ...info};
      for (const [key, image] of state.tiles) {
        if (!key.endsWith("#-")) { image.close(); state.tiles.delete(key); }
      }
      redraw();
      $("status").textContent = `Captura · ${info.changedRegions} regiones modificadas`;
    } catch (e) { err(e.message); }
    finally { $("refresh").disabled = false; }
  };
  $("metrics").onclick = async () => {
    const token = state.inspectToken;
    $("metrics").disabled = true;
    try {
      const [x, z] = (state.selected || [state.x, state.z]).map(v => clamp(Math.floor(v / 16) * 16, -LIMIT, LIMIT-16));
      const data = await request("/api/metrics?" + query("compare", {x, z, size:16, step:1})).then(r => r.json());
      if (token !== state.inspectToken || state.mode !== "compare") return;
      $("metric-summary").textContent = data.n
        ? `Δ en chunk ${x/16}, ${z/16} (${data.n}/${data.total} columnas)\nExactas: ${data.exact} · ±1: ${data.within1}\nMAE ${data.mae.toFixed(2)} · máximo ${data.max} bloques`
        : "No hay columnas comparables en ese chunk.";
    } catch (e) { err(e.message); }
    finally { $("metrics").disabled = false; }
  };
  if (params.get("inspect") === "1") inspectAt(state.x, state.z);
}
if (new URLSearchParams(location.search).has("embed")) document.body.classList.add("embedded");
main().catch(e => {
  $("status").textContent = "No disponible";
  err(e.message);
  $("retry").textContent = "Reintentar carga";
  $("retry").onclick = () => location.reload();
  if ($("atlas-options").offsetWidth) $("atlas-options").click();
});
