import {TraceWorld, Tracer, sampleFrame} from "./trace-core.mjs";

let world, tracer, accumulation, frameKey="", spp=0;

self.onmessage=({data:m})=>{
  if (m.type==="init") {
    world=new TraceWorld(m.format);
    tracer=new Tracer(world);
    return;
  }
  if (m.type==="add") {world.add(m.cx,m.cz,new Uint8Array(m.data));return;}
  if (m.type==="remove") {world.remove(m.cx,m.cz);return;}
  if (m.type!=="frame") return;
  try {
    const start=performance.now(), {width,height,moving}=m;
    const k=`${m.epoch}/${width}/${height}/${world.revision}`;
    if (k!==frameKey || moving) {
      const n=width*height*3;
      if (accumulation?.length===n) accumulation.fill(0);
      else accumulation=new Float32Array(n);
      spp=0;
      frameKey=k;
    }
    const rgba=new Uint8ClampedArray(width*height*4);
    sampleFrame(tracer,m.camera,width,height,spp++,accumulation,rgba,moving);
    self.postMessage({type:"frame",data:rgba.buffer,width,height,spp,moving,epoch:m.epoch,
      ms:performance.now()-start},[rgba.buffer]);
  } catch (e) {
    self.postMessage({type:"error",message:e.message});
  }
};
