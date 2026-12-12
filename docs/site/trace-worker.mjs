import {TraceWorld, Tracer, rowsInLane, sampleFrame} from "./trace-core.mjs";

let world,tracer,lane,count,accumulation,frameKey="",spp=0,fence;

self.onmessage=({data:m})=>{
  if (m.type==="init") {
    world=new TraceWorld(m.format);
    tracer=new Tracer(world);
    lane=m.lane;count=m.count;
    fence=m.fence?new Int32Array(m.fence):null;
    return;
  }
  if (m.type==="add") {world.add(m.cx,m.cz,new Uint8Array(m.data),m.mask);return;}
  if (m.type==="remove") {world.remove(m.cx,m.cz);return;}
  if (m.type!=="frame") return;
  try {
    const start=performance.now(),{width,height,moving,bounces}=m;
    const k=`${m.epoch}/${width}/${height}/${bounces}/${world.revision}`;
    const pixels=width*rowsInLane(height,lane,count);
    if (k!==frameKey || moving) {
      if (accumulation?.length===pixels*3) accumulation.fill(0);
      else accumulation=new Float32Array(pixels*3);
      spp=0;
      frameKey=k;
    }
    const rgba=new Uint8ClampedArray(m.pixels ?? pixels*4);
    sampleFrame(tracer,m.camera,width,height,spp++,accumulation,rgba,bounces,lane,count,!!m.pixels);
    if (fence) Atomics.store(fence,lane,m.id);
    const response={type:"frame",id:m.id,spp,ms:performance.now()-start};
    if (m.pixels) self.postMessage(response);
    else self.postMessage({...response,data:rgba.buffer},[rgba.buffer]);
  } catch (e) {
    self.postMessage({type:"error",message:e.message});
  }
};
