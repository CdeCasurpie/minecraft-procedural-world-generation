import {sectionMask} from "./trace-core.mjs";

const SETTLE=140;
const PASSES=12;
const MAX_POOL=12;
const clamp=(n,min,max)=>Math.min(max,Math.max(min,n));

export class TraceView {
  constructor(canvas,status,failed,poolLimit=0) {
    this.canvas=canvas;
    this.status=status;
    this.failed=failed;
    this.ctx=canvas.getContext("2d",{alpha:false});
    this.width=160;
    this.bounces=2;
    this.epoch=0;
    this.qualityRev=0;
    this.serial=0;
    this.pool=[];
    const available=Math.max(1,(navigator.hardwareConcurrency || 4)-1);
    const limit=clamp(Math.trunc(Number(poolLimit))||MAX_POOL,1,MAX_POOL);
    this.poolSize=Math.min(available,limit);
  }
  quality(width,bounces) {
    width=clamp(Math.round(Number(width)/16)*16||160,64,384);
    bounces=clamp(Math.trunc(Number(bounces))||0,0,6);
    if (width===this.width && bounces===this.bounces) return;
    this.width=width; this.bounces=bounces;
    this.qualityRev++; this.epoch++;
    this.motionWidth=this.defaultMotionWidth();
    this.motionMS=0;
  }
  defaultMotionWidth() {
    return clamp(Math.round(this.width*.65/16)*16,48,this.width);
  }
  start(format,origin,items) {
    if (this.pool.length) return;
    if (!this.ctx || typeof Worker==="undefined") throw new Error("Tu navegador no ofrece Canvas 2D y workers.");
    this.origin=origin;
    this.format=format;
    this.shared=globalThis.crossOriginIsolated && typeof SharedArrayBuffer!=="undefined";
    this.fence=this.shared?new Int32Array(new SharedArrayBuffer(this.poolSize*4)):null;
    this.sharedPixels=null;
    this.assembled=null;
    this.frame=null;
    this.epoch++;
    this.lastPose=null;
    this.stillAt=0;
    this.previousMoving=null;
    this.motionWidth=this.defaultMotionWidth();
    this.motionMS=0;
    this.drawnEpoch=-1;
    this.spp=0;
    Object.assign(this.canvas.dataset,{spp:"0",workers:this.poolSize,shared:String(!!this.shared)});
    this.canvas.hidden=false;
    this.status.hidden=false;
    this.status.textContent=`CPU · preparando ${this.poolSize} hilos…`;
    for (let lane=0;lane<this.poolSize;lane++) {
      const worker=new Worker(new URL("./trace-worker.mjs", import.meta.url),{type:"module"});
      this.pool.push(worker);
      worker.onmessage=({data})=>{
        if (this.pool[lane]===worker) this.receive(data,lane);
      };
      worker.onerror=()=>{
        if (this.pool[lane]===worker) this.failed("No se pudo iniciar un worker.");
      };
      worker.postMessage({type:"init",format,lane,count:this.poolSize,fence:this.fence?.buffer});
    }
    for (const {cx,cz,chunk} of items) this.chunk("add",cx,cz,chunk);
  }
  stop() {
    for (const worker of this.pool) worker.terminate();
    this.pool.length=0;
    this.frame=null;
    this.fence=null;
    this.sharedPixels=null;
    this.assembled=null;
    this.canvas.hidden=true;
    this.status.hidden=true;
  }
  chunk(type,x,z,chunk) {
    if (!this.pool.length) return;
    this.epoch++;
    const msg={type,cx:x-this.origin.x/16,cz:z-this.origin.z/16};
    if (type==="add") {
      const {size,halo,minY,maxY,water}=this.format;
      msg.mask=sectionMask(chunk.data,minY,maxY,size+2*halo,halo,water);
      if (this.shared) {
        msg.data=new SharedArrayBuffer(chunk.data.length);
        new Uint8Array(msg.data).set(chunk.data);
      } else msg.data=chunk.data; // structured-clone leaves physics data intact
    }
    for (const worker of this.pool) worker.postMessage(msg);
  }
  receive(message,lane) {
    if (message.type==="error") {this.failed(message.message);return;}
    const f=this.frame;
    if (!f || message.type!=="frame" || f.id!==message.id) return;
    if (this.shared) {
      if (Atomics.load(this.fence,lane)!==f.id) {
        this.failed("El worker no completó su parte del fotograma.");
        return;
      }
    } else {
      const part=new Uint8ClampedArray(message.data), stride=f.width*4;
      for(let dst=lane*stride,src=0;src<part.length;dst+=stride*this.poolSize,src+=stride) {
        this.assembled.set(part.subarray(src,src+stride),dst);
      }
    }
    f.left--;
    f.compute=Math.max(f.compute,message.ms);
    if (f.left) return;
    const latency=performance.now()-f.start;
    this.frame=null;
    if (f.qualityRev!==this.qualityRev) return;
    const canvas=this.canvas;
    if (canvas.width!==f.width) canvas.width=f.width;
    if (canvas.height!==f.height) canvas.height=f.height;
    if (this.shared) this.assembled.set(this.sharedPixels);
    this.ctx.putImageData(new ImageData(this.assembled,f.width,f.height),0,0);
    this.drawnEpoch=f.epoch;
    this.spp=message.spp;
    Object.assign(canvas.dataset,{spp:this.spp,ms:f.compute.toFixed(1),
      latency:latency.toFixed(1),bounces:f.bounces});
    this.status.textContent=`CPU · ${this.poolSize} hilos · ${f.width}×${f.height} · ${f.bounces} reb · ${this.spp} spp · ${Math.round(latency)} ms`;
    if (f.moving) this.adapt(latency);
  }
  adapt(ms) {
    this.motionMS=this.motionMS ? .82*this.motionMS+.18*ms : ms;
    if (this.motionMS>37 && this.motionWidth>48) {
      this.motionWidth-=16;
      this.motionMS=0;
    } else if (this.motionMS<13 && this.motionWidth<this.width) {
      this.motionWidth+=16;
      this.motionMS=0;
    }
  }
  tick(now,pose,aspect,camera) {
    if (!this.pool.length) return;
    if (!this.lastPose || pose.some((v,i)=>Math.abs(v-this.lastPose[i])>(i<3?.023:.002))) {
      this.lastPose=pose;
      this.stillAt=now+SETTLE;
      this.epoch++;
    }
    const moving=now<this.stillAt;
    if (this.previousMoving!==moving) {this.previousMoving=moving;this.epoch++;}
    if (this.aspect!==aspect) {this.aspect=aspect;this.epoch++;}
    if (this.frame || (!moving && this.drawnEpoch===this.epoch && this.spp>=PASSES)) return;
    const width=moving?this.motionWidth:this.width;
    const height=clamp(Math.round(width/aspect),24,288);
    const n=width*height*4;
    if (this.assembled?.length!==n) {
      this.assembled=new Uint8ClampedArray(n);
      if (this.shared) this.sharedPixels=new Uint8ClampedArray(new SharedArrayBuffer(n));
    }
    // Only one pass in flight. The latest camera is picked on the next RAF.
    const id=++this.serial, bounces=this.bounces;
    this.frame={id,left:this.poolSize,width,height,moving,bounces,epoch:this.epoch,
      qualityRev:this.qualityRev,compute:0,start:performance.now()};
    const msg={type:"frame",id,width,height,moving,bounces,camera:camera(),
      epoch:this.epoch,pixels:this.sharedPixels?.buffer};
    for (const worker of this.pool) worker.postMessage(msg);
  }
}
