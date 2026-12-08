// The game/input loop never waits on the worker and never queues a second frame.
const SETTLE=200;
const PASSES=12;
const MIN_INTERVAL=50;

export class TraceView {
  constructor(canvas,status,failed) {
    this.canvas=canvas;
    this.status=status;
    this.failed=failed;
    this.ctx=canvas.getContext("2d",{alpha:false});
    this.epoch=0;
  }
  start(format,origin,items) {
    if (this.worker) return;
    if (!this.ctx || typeof Worker==="undefined") throw new Error("Tu navegador no ofrece Canvas 2D y workers.");
    this.origin=origin;
    this.worker=new Worker("/trace-worker.mjs",{type:"module"});
    this.busy=false;
    this.epoch++;
    this.lastPose=null;
    this.next=0;
    this.stillAt=0;
    this.previousMoving=null;
    this.fastWidth=96;
    this.fastMs=0;
    this.drawnEpoch=-1;
    this.spp=0;
    this.canvas.dataset.spp="0";
    this.canvas.hidden=false;
    this.status.hidden=false;
    this.status.textContent="CPU · preparando…";
    this.worker.onmessage=({data:m})=>{
      this.busy=false;
      if (m.type==="error") {this.failed(m.message);return;}
      if (m.type!=="frame") return;
      const canvas=this.canvas;
      if (canvas.width!==m.width) canvas.width=m.width;
      if (canvas.height!==m.height) canvas.height=m.height;
      this.ctx.putImageData(new ImageData(new Uint8ClampedArray(m.data),m.width,m.height),0,0);
      this.drawnEpoch=m.epoch;
      this.spp=m.spp;
      canvas.dataset.spp=String(m.spp);
      canvas.dataset.ms=m.ms.toFixed(1);
      this.status.textContent=`CPU · ${m.width}×${m.height} · ${m.spp} spp · ${Math.round(m.ms)} ms`;
      if (m.moving) {
        this.fastMs=this.fastMs ? .8*this.fastMs+.2*m.ms : m.ms;
        if (this.fastMs>57 && this.fastWidth>64) {
          this.fastWidth-=16;
          this.fastMs=0;
          this.epoch++;
        } else if (this.fastMs<21 && this.fastWidth<96) {
          this.fastWidth+=16;
          this.fastMs=0;
          this.epoch++;
        }
      }
    };
    this.worker.onerror=()=>{
      if (this.worker) this.failed("No se pudo iniciar el worker.");
    };
    this.worker.postMessage({type:"init",format});
    for (const {cx,cz,chunk} of items) this.chunk("add",cx,cz,chunk);
  }
  stop() {
    this.worker?.terminate();
    this.worker=null;
    this.canvas.hidden=true;
    this.status.hidden=true;
  }
  chunk(type,x,z,chunk) {
    if (!this.worker) return;
    this.epoch++;
    const msg={type,cx:x-this.origin.x/16,cz:z-this.origin.z/16};
    if (type==="add") {
      msg.data=chunk.data.slice().buffer; // the game still needs the original for collision
      this.worker.postMessage(msg,[msg.data]);
    } else this.worker.postMessage(msg);
  }
  tick(now,pose,aspect,camera) {
    if (!this.worker) return;
    if (!this.lastPose || pose.some((v,i)=>Math.abs(v-this.lastPose[i])>(i<3?.023:.002))) {
      this.lastPose=pose;
      this.stillAt=now+SETTLE;
      this.epoch++;
    }
    const moving=now<this.stillAt;
    if (this.previousMoving!==moving) {this.previousMoving=moving;this.epoch++;}
    if (this.aspect!==aspect) {this.aspect=aspect;this.epoch++;}
    if (this.busy || now<this.next || (!moving && this.drawnEpoch===this.epoch && this.spp>=PASSES)) return;
    const width=moving?this.fastWidth:160, height=Math.max(32,Math.min(moving?72:112,Math.round(width/aspect)));
    this.busy=true;
    this.next=now+MIN_INTERVAL;
    this.worker.postMessage({type:"frame",width,height,moving,camera:camera(),epoch:this.epoch});
  }
}
