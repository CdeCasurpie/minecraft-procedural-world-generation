import {fetchWorld} from "./web-client.mjs";
import * as THREE from "./vendor/three.module.min.js";
import {Capsule, HEIGHT, RADIUS} from "./motion.mjs";
import {Chunk, meshChunk} from "./voxel-mesh.mjs";
import {TraceView} from "./trace-view.mjs";

const $ = id => document.getElementById(id);
const clamp = (v,lo,hi) => Math.min(hi,Math.max(lo,v));
const keyOf = (x,z) => `${x},${z}`;
const canvas = $("game");
const MATERIAL_NAMES = {stone:"piedra",deepslate:"pizarra profunda",water:"agua",bedrock:"roca base",
  terracotta:"terracota",sand:"arena",snow_block:"nieve",gravel:"grava",grass_block:"césped"};

async function fetchLocal(path, signal) {
  const result = await fetchWorld(path, {signal});
  if (!result.ok) {
    const message = (await result.json().catch(() => ({}))).error;
    throw new Error(message || `HTTP ${result.status}`);
  }
  return result;
}

function materialGeometry(data) {
  const shape = new THREE.BufferGeometry();
  shape.setAttribute("position", new THREE.Float32BufferAttribute(data.position, 3));
  shape.setAttribute("normal", new THREE.Float32BufferAttribute(data.normal, 3));
  shape.setAttribute("color", new THREE.Float32BufferAttribute(data.color, 3));
  shape.setIndex(data.index);
  shape.computeBoundingSphere();
  return shape;
}

class Stream {
  constructor(scene, seed, format, origin, withMeshes) {
    this.scene = scene;
    this.seed = seed;
    this.format = format;
    this.origin = origin;
    this.withMeshes = withMeshes;
    this.items = new Map();
    this.pending = new Map();
    this.errors = new Map();
    this.colors = format.palette.map(({rgb}) => {
      const c = new THREE.Color().setRGB(...rgb.map(n => n/255), THREE.SRGBColorSpace);
      return c.toArray();
    });
    this.land = new THREE.MeshLambertMaterial({vertexColors:true});
    this.water = new THREE.MeshLambertMaterial({vertexColors:true, transparent:true, opacity:.66,
      depthWrite:false, side:THREE.DoubleSide});
  }
  blockAt = (x,y,z) => {
    const {size,minY} = this.format;
    if (y < minY) return 1;
    const cx = Math.floor(x/size), cz = Math.floor(z/size);
    return this.items.get(keyOf(cx,cz))?.chunk.block(x-cx*size,y,z-cz*size);
  };
  surfaceAt(x,z) {
    const {size} = this.format;
    const cx = Math.floor(x/size), cz = Math.floor(z/size);
    const c = this.items.get(keyOf(cx,cz))?.chunk;
    if (!c) return null;
    const a=x-cx*size,b=z-cz*size,top=c.top(a,b);
    const water = top < this.format.sea-1;
    return {id:water ? this.format.water : c.block(a,top,b), y:water ? this.format.sea-1 : top};
  }
  async load(cx,cz,signal) {
    const url = "/api/voxels?" + new URLSearchParams({cx,cz,seed:this.seed});
    const response = await fetchLocal(url, signal);
    const data = new Uint8Array(await response.arrayBuffer());
    if (signal?.aborted) return null;
    const chunk = new Chunk(cx,cz,data,this.format);
    const group = new THREE.Group();
    group.position.set(cx*chunk.size-this.origin.x,0,cz*chunk.size-this.origin.z);
    if (this.withMeshes) {
      const output = meshChunk(chunk,this.colors);
      for (const [sh, mat] of [[output.land,this.land],[output.water,this.water]]) {
        if (sh.position.length) group.add(new THREE.Mesh(materialGeometry(sh),mat));
      }
    }
    this.scene.add(group);
    this.items.set(keyOf(cx,cz), {cx,cz,chunk,group});
    this.onChange?.("add",cx,cz,chunk);
    return chunk;
  }
  schedule(x,z,radius) {
    const {size,bounds:[lo,hi]} = this.format;
    const cx = Math.floor(x/size), cz = Math.floor(z/size);
    const distance = (a,b) => Math.max(Math.abs(a-cx),Math.abs(b-cz));
    for (const [key,item] of this.items) {
      // Keep one ring of hysteresis instead of reloading when walking on a seam.
      if (distance(item.cx,item.cz) <= radius+1) continue;
      this.scene.remove(item.group);
      for (const mesh of item.group.children) mesh.geometry.dispose();
      this.items.delete(key);
      this.onChange?.("remove",item.cx,item.cz,item.chunk);
    }
    for (const [key,req] of this.pending) {
      if (distance(req.x,req.z) > radius+1) req.controller.abort();
    }
    const now = performance.now(), candidates = [];
    let ready = 0;
    for (let a = Math.max(cx-radius,lo); a <= Math.min(cx+radius,hi); a++) {
      for (let b = Math.max(cz-radius,lo); b <= Math.min(cz+radius,hi); b++) {
        const key = keyOf(a,b);
        if (this.items.has(key)) { ready++; continue; }
        if (!this.pending.has(key) && (this.errors.get(key)?.retry || 0) < now) {
          candidates.push({x:a,z:b,key,priority:(a+.5-x/size)**2+(b+.5-z/size)**2});
        }
      }
    }
    candidates.sort((a,b) => a.priority-b.priority);
    for (const c of candidates.slice(0,Math.max(0,2-this.pending.size))) {
      const controller = new AbortController();
      this.pending.set(c.key, {...c,controller});
      this.load(c.x,c.z,controller.signal).then(() => this.errors.delete(c.key)).catch(e => {
        if (e.name !== "AbortError") this.errors.set(c.key,{retry:performance.now()+2500,message:e.message});
      }).finally(() => this.pending.delete(c.key));
    }
    for (const [key,item] of this.errors) if (now > item.retry + 10000) this.errors.delete(key);
    return ready;
  }
}

function spawnPosition(chunk,x,z,sea) {
  const {size} = chunk;
  let best = Infinity, position;
  for (let j=0;j<size;j++) for (let i=0;i<size;i++) {
    const wx = chunk.cx*size+i, wz = chunk.cz*size+j;
    const top = chunk.top(i,j);
    const score = (wx-x)**2+(wz-z)**2+(top < sea-1 ? 1000 : 0);
    if (score >= best) continue;
    best = score; position = {x:wx+.5, y:Math.max(top+1,sea-1)+.05,z:wz+.5};
  }
  return position;
}

function character() {
  const body = new THREE.Group();
  const shell = new THREE.Mesh(new THREE.CapsuleGeometry(RADIUS, HEIGHT-2*RADIUS, 8, 16),
    new THREE.MeshLambertMaterial({color:0xffa655}));
  shell.position.y = HEIGHT/2;
  body.add(shell);
  const eye = new THREE.BoxGeometry(.065,.083,.05);
  const dark = new THREE.MeshLambertMaterial({color:0x1b2834});
  for (const x of [-.095,.095]) {
    const m = new THREE.Mesh(eye,dark);
    m.position.set(x,1.42,-.277);
    body.add(m);
  }
  return body;
}

function seedValue(value,fallback) {
  if (!/^[+-]?[0-9]{1,19}$/.test(value || "")) return fallback;
  const n = BigInt(value);
  return n < -(1n<<63n) || n >= 1n<<63n ? fallback : n.toString();
}

async function start() {
  const [app, format] = await Promise.all(["/api/info","/api/voxel-info"].map(p => fetchLocal(p).then(r => r.json())));
  if (!app.jar) throw new Error("Se necesita el cliente oficial Java 26.3 para generar el terreno.");
  if (format.format !== "worldlab-voxel/1") throw new Error("El servidor no ofrece un formato de volumen compatible.");
  const query = new URLSearchParams(location.search);
  if (query.has("embed")) document.body.classList.add("embedded");
  const seed = seedValue(query.get("seed"), app.seed);
  const {size, bounds:[lo,hi]} = format;
  const coordinate = (k,def) => clamp(Math.trunc(Number(query.get(k) ?? def) || 0),lo*size,(hi+1)*size-1);
  const x = coordinate("x",app.center[0]), z = coordinate("z",app.center[1]);
  const origin = {x:Math.floor(x/size)*size, z:Math.floor(z/size)*size};
  $("seed-hud").textContent = `SEMILLA ${seed}`;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xa1ccdc);
  scene.fog = new THREE.Fog(0xa1ccdc,22,49);
  let renderer=null, webgl=true;
  try {
    renderer = new THREE.WebGLRenderer({canvas,antialias:true});
  } catch {
    webgl=false;
  }
  renderer?.setPixelRatio(Math.min(devicePixelRatio,1.7));
  const camera = new THREE.PerspectiveCamera(69,1,.04,200);
  const hemi = new THREE.HemisphereLight(0xf0fbff,0x69706b,1.55);
  const sun = new THREE.DirectionalLight(0xffe4bd,2);
  sun.position.set(-80,120,-50);
  scene.add(hemi,sun);
  const avatar = character();
  scene.add(avatar);
  const stream = new Stream(scene,seed,format,origin,!!renderer);
  const player = new Capsule(format.water);
  let useTrace=false;
  const renderButton=$("render-mode"), traceStatus=$("trace-status");
  const quality=$("trace-quality"), widthSlider=$("trace-width"), bounceSlider=$("trace-bounces");
  const trace=new TraceView($("trace-view"),traceStatus,message=>{
    setRenderMode(false);
    traceStatus.hidden=false;
    traceStatus.textContent=`Path tracer: ${message}`;
  },query.get("workers"));
  stream.onChange=(...args)=>trace.chunk(...args);
  function setRenderMode(on) {
    useTrace=on;
    quality.hidden=!on;
    renderButton.setAttribute("aria-pressed",String(on));
    renderButton.textContent=on?"Renderizador: trazador CPU · P":"Renderizador: WebGL · P";
    if (on) {
      try {trace.start(format,origin,stream.items.values());}
      catch (e) {
        setRenderMode(false);
        traceStatus.hidden=false;
        traceStatus.textContent=e.message;
      }
    } else trace.stop();
  }
  canvas.addEventListener("webglcontextlost",e=>{
    e.preventDefault();
    webgl=false;
    renderButton.disabled=true;
    setRenderMode(true);
  });
  canvas.addEventListener("webglcontextrestored",()=>{
    webgl=true;
    renderButton.disabled=false;
    renderButton.title="Alternar renderer (P)";
  });
  const initial = await stream.load(origin.x/size,origin.z/size);
  const respawn = spawnPosition(initial,x,z,format.sea);
  player.teleport(respawn);
  let drawable=false;
  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    drawable=Boolean(w && h);
    if (!drawable) return;
    renderer?.setSize(w,h,false);
    camera.aspect = w/h;
    camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  const defaultPitch = -.50;
  let yaw=0, pitch=defaultPitch, distance=5.5, third=true, enabled=false;
  let jump=false, lastSpace=-Infinity, drag=null, lockedAt=-Infinity;
  const pressed = new Set(), touchKeys = new Map();
  const pointerButton=$("pointer-toggle"), pointerNote=$("pointer-note"), controls=$("world-controls");
  const isLocked=() => document.pointerLockElement === canvas;
  const clearInput=() => {pressed.clear(); touchKeys.clear(); jump=false; drag=null; lastSpace=-Infinity;};
  const forward = new THREE.Vector3(), aim = new THREE.Vector3(), eye = new THREE.Vector3();
  const keys = new Set(["KeyW","KeyA","KeyS","KeyD","ArrowUp","ArrowDown","ArrowLeft","ArrowRight",
    "Space","ShiftLeft","ShiftRight","KeyC","KeyF","KeyV","KeyR","KeyP"]);
  const pointerError = () => {
    pointerNote.hidden = false;
    pointerNote.textContent = "No se pudo capturar el ratón. Puedes mirar arrastrando.";
  };
  const togglePointer = () => {
    if (!enabled) return;
    if (isLocked()) { document.exitPointerLock(); return; }
    pointerNote.hidden = true;
    canvas.focus({preventScroll:true});
    try {
      if (!canvas.requestPointerLock) pointerError();
      else canvas.requestPointerLock()?.catch(pointerError);
    } catch { pointerError(); }
  };
  const enter = () => {
    enabled = true;
    $("welcome").hidden = true;
    document.querySelector(".touch-move").hidden = false;
    for (const id of ["pointer-toggle", "flight", "camera", "respawn"]) $(id).disabled = false;
    canvas.focus({preventScroll:true});
  };
  const flight = () => {
    player.toggleFlight();
    $("flight").setAttribute("aria-pressed",String(player.flying));
  };
  const changeCamera = () => {
    third = !third;
    $("camera-hud").textContent = third ? "3.ª PERSONA" : "1.ª PERSONA";
  };
  const reset = () => {
    player.teleport(respawn);
    if (player.flying) flight();
    yaw=0; pitch=defaultPitch; lastSpace=-Infinity; pressed.clear(); jump=false;
  };
  $("enter-game").onclick = enter;
  $("enter-game").disabled = false;
  $("game-error").textContent = matchMedia("(pointer: coarse)").matches
    ? "Usa las flechas en pantalla · arrastra para mirar."
    : "WASD para moverte · arrastra para mirar.";
  pointerButton.onclick = togglePointer;
  $("flight").onclick = () => { if (enabled) flight(); };
  $("camera").onclick = () => { if (enabled) changeCamera(); };
  $("respawn").onclick = () => { if (enabled) reset(); };
  renderButton.disabled=!webgl;
  if (!webgl) renderButton.title="WebGL 2 no está disponible. El modo CPU sigue funcionando.";
  if (!webgl || query.get("renderer")==="cpu") setRenderMode(true);
  renderButton.onclick=()=>setRenderMode(!useTrace);
  function applyTraceQuality() {
    trace.quality(widthSlider.value,bounceSlider.value);
    $("trace-width-value").value=`${widthSlider.value} px`;
    $("trace-bounces-value").value=bounceSlider.value;
  }
  widthSlider.addEventListener("input",applyTraceQuality);
  bounceSlider.addEventListener("input",applyTraceQuality);
  canvas.addEventListener("blur", clearInput);
  applyTraceQuality();
  window.addEventListener("keydown", e => {
    if (!enabled || (e.target !== canvas && !isLocked()) || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.code === "KeyL" && !e.repeat) { e.preventDefault(); togglePointer(); return; }
    if (!keys.has(e.code)) return;
    e.preventDefault();
    pressed.add(e.code);
    if (e.repeat) return;
    if (e.code === "Space") {
      const now = e.timeStamp;
      if (now-lastSpace < 300) { flight(); lastSpace=-Infinity; jump=false; }
      else { lastSpace=now; jump=true; }
    }
    if (e.code === "KeyF") { flight(); lastSpace=-Infinity; }
    if (e.code === "KeyV") changeCamera();
    if (e.code === "KeyR") reset();
    if (e.code === "KeyP" && webgl) setRenderMode(!useTrace);
  });
  window.addEventListener("keyup", e => pressed.delete(e.code));
  window.addEventListener("blur", clearInput);
  canvas.dataset.pointer = "free";
  document.addEventListener("pointerlockerror", pointerError);
  document.addEventListener("pointerlockchange", () => {
    clearInput();
    const locked = isLocked();
    canvas.dataset.pointer = locked ? "locked" : "free";
    pointerButton.setAttribute("aria-pressed", String(locked));
    pointerButton.textContent = locked ? "Liberar · Esc" : "Capturar ratón";
    pointerNote.hidden = true;
    if (locked) { lockedAt = performance.now(); controls.open = false; }
  });
  canvas.addEventListener("pointerdown", e => {
    if (!enabled || e.button !== 0) return;
    canvas.focus({preventScroll:true});
    if (isLocked() || drag) return;
    drag = {id:e.pointerId, x:e.clientX, y:e.clientY};
    canvas.setPointerCapture(e.pointerId);
  });
  for (const event of ["pointerup", "pointercancel", "lostpointercapture"]) {
    canvas.addEventListener(event, e => { if (drag?.id === e.pointerId) drag=null; });
  }
  for (const control of document.querySelectorAll("[data-move]")) {
    control.addEventListener("pointerdown", e => {
      if (!enabled || e.button !== 0) return;
      e.preventDefault();
      control.setPointerCapture(e.pointerId);
      touchKeys.set(e.pointerId, control.dataset.move);
      if (control.dataset.move === "Space") jump = true;
    });
    for (const event of ["pointerup", "pointercancel", "lostpointercapture"]) {
      control.addEventListener(event, e => touchKeys.delete(e.pointerId));
    }
  }
  window.addEventListener("pointermove", e => {
    if (!enabled) return;
    let dx, dy;
    if (isLocked()) {
      if (performance.now()-lockedAt < 120) return;
      dx=e.movementX; dy=e.movementY;
    } else if (drag?.id === e.pointerId) {
      dx=e.clientX-drag.x; dy=e.clientY-drag.y;
      drag.x=e.clientX; drag.y=e.clientY;
    } else return;
    yaw += clamp(dx,-250,250)*.0025;
    pitch = clamp(pitch-clamp(dy,-250,250)*.0025,-1.37,1.37);
  });
  canvas.addEventListener("wheel",e => {
    if (!enabled) return;
    e.preventDefault(); distance=clamp(distance+e.deltaY*.008,2.5,13);
  },{passive:false});

  function view() {
    const p = player.pos;
    avatar.position.set(p.x-origin.x,p.y,p.z-origin.z);
    avatar.rotation.y = -yaw;
    avatar.visible = third;
    aim.set(avatar.position.x,p.y+(third ? 1.22 : 1.58),avatar.position.z);
    if (!enabled) {
      const height = stream.surfaceAt(Math.floor(p.x),Math.floor(p.z))?.y ?? p.y;
      camera.position.set(aim.x+9,Math.max(height,p.y,format.sea)+17,aim.z+11);
      camera.lookAt(aim);
      return;
    }
    forward.set(Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),-Math.cos(yaw)*Math.cos(pitch));
    if (third) {
      let visibleDistance = distance;
      for (let t=.25;t<=distance;t+=.19) {
        eye.copy(aim).addScaledVector(forward,-t);
        const v=stream.blockAt(Math.floor(eye.x+origin.x), Math.floor(eye.y), Math.floor(eye.z+origin.z));
        if (v !== undefined && v !== 0 && v !== format.water) { visibleDistance=Math.max(.18,t-.22); break; }
      }
      camera.position.copy(aim).addScaledVector(forward,-visibleDistance);
      camera.lookAt(aim);
    } else {
      camera.position.copy(aim);
      camera.lookAt(eye.copy(aim).add(forward));
    }
  }
  const axisX = new THREE.Vector3(), axisY = new THREE.Vector3(), axisZ = new THREE.Vector3();
  const scaleY = Math.tan(camera.fov*Math.PI/360);
  function traceCamera() {
    axisX.set(1,0,0).applyQuaternion(camera.quaternion);
    axisY.set(0,1,0).applyQuaternion(camera.quaternion);
    axisZ.set(0,0,-1).applyQuaternion(camera.quaternion);
    return {eye:camera.position.toArray(),right:axisX.toArray(),up:axisY.toArray(),forward:axisZ.toArray(),
      scaleY,scaleX:scaleY*camera.aspect,
      person:third?[avatar.position.x,avatar.position.y,avatar.position.z,RADIUS,HEIGHT]:null};
  }
  const input = () => {
    const held = touchKeys.size ? new Set(touchKeys.values()) : pressed;
    const has = (...list) => list.some(k => pressed.has(k) || held.has(k));
    return {
      side:Number(has("KeyD","ArrowRight"))-Number(has("KeyA","ArrowLeft")),
      forward:Number(has("KeyW","ArrowUp"))-Number(has("KeyS","ArrowDown")),
      up:has("Space"), down:has("ShiftLeft","ShiftRight"), jump,
      sprint:has("KeyC"),
    };
  };
  let previous=performance.now(), statusTime=-Infinity;
  function frame(now) {
    requestAnimationFrame(frame);
    if (!drawable) { previous=now; return; }
    if (enabled) player.advance((now-previous)/1000,input(),yaw,stream.blockAt);
    previous=now;
    jump=false;
    if (now-statusTime > 190) {
      statusTime=now;
      const {x,y,z}=player.pos, cx=Math.floor(x/size), cz=Math.floor(z/size);
      const ready=stream.schedule(x,z,player.flying ? 3 : 2);
      const mode=player.flying ? "VUELO" : player.swimming ? "AGUA" : player.grounded ? "EN TIERRA" : "EN AIRE";
      scene.fog.far = player.flying ? 62 : 49;
      $("world-coords").textContent = `X ${x.toFixed(1)} · Y ${y.toFixed(1)} · Z ${z.toFixed(1)}`;
      $("move-mode").textContent=mode;
      const surface=stream.surfaceAt(Math.floor(x),Math.floor(z));
      const material=surface && format.palette[surface.id]?.id.split(":")[1];
      $("material-hud").textContent=material ? `${MATERIAL_NAMES[material] || material} · Y ${surface.y}` : "SUPERFICIE —";
      $("stream-status").textContent=stream.errors.size ? `Chunks: ${ready} · reintentando` : `● Chunks ${ready} · ${cx}, ${cz}`;
      $("back-atlas").href="atlas.html?"+new URLSearchParams({seed,x:Math.floor(x),z:Math.floor(z)});
      Object.assign(canvas.dataset,{ready:"true",chunks:ready,x,y,z,mode,camera:third ? "third" : "first",
        pitch:pitch.toFixed(3),triangles:renderer?.info.render.triangles ?? 0});
    }
    view();
    if (useTrace) {
      const pose=[...camera.position.toArray(),...camera.quaternion.toArray(),...avatar.position.toArray(),Number(third)];
      trace.tick(now,pose,camera.aspect,traceCamera);
    } else if (webgl) renderer.render(scene,camera);
  }
  requestAnimationFrame(frame);
}

start().catch(e => {
  $("stream-status").textContent = "No disponible";
  $("game-error").textContent = e.message;
  const retry = $("enter-game");
  retry.textContent = "Reintentar carga";
  retry.disabled = false;
  retry.onclick = () => location.reload();
});
