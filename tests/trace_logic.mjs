import assert from "node:assert/strict";
import {test} from "node:test";
import {TraceWorld,Tracer,fresnel,reflect,refract,rowsInLane,sampleFrame,sectionMask} from "../worldlab/static/trace-core.mjs";

const format={minY:-16,maxY:31,water:2,size:16,halo:1,
  palette:[{rgb:[0,0,0]},{rgb:[140,160,120]},{rgb:[36,117,171]}]};
const S=18;
function voxel(world,cx,cz,write) {
  const data=new Uint8Array((format.maxY-format.minY+1)*S*S);
  const set=(x,y,z,v)=>{data[((y-format.minY)*S+z+1)*S+x+1]=v;};
  write(set);
  world.add(cx,cz,data);
}
function plane(world) {
  for(let z=-1;z<=1;z++) for(let x=-1;x<=1;x++) {
    voxel(world,x,z,set=>{
      for (let a=0;a<16;a++) for(let b=0;b<16;b++) set(a,0,b,1);
    });
  }
}

test("DDA skips empty sections and meets the same voxel/normal from negative chunks",()=>{
  const w=new TraceWorld(format), hit={};
  voxel(w,-2,-1,set=>set(15,0,15,1));
  assert(w.trace(3.5,.5,-.5,-1,0,0,32,0,hit));
  assert.deepEqual(hit,{id:1,t:19.5,nx:1,ny:0,nz:0});
  assert(w.trace(-16.5,31.5,-.5,0,-1,0,60,0,hit));
  assert.deepEqual(hit,{id:1,t:30.5,nx:0,ny:1,nz:0});
  assert(!w.trace(-16.5,31.5,-.5,0,1,0,60,0,hit));
  w.remove(-2,-1);
  assert(!w.trace(3.5,.5,-.5,-1,0,0,32,0,hit));
});

test("water has both interfaces and is transparent to shadow rays",()=>{
  const w=new TraceWorld(format), hit={};
  voxel(w,0,0,set=>{
    for(let y=1;y<20;y++) set(0,y,0,2);
    set(0,0,0,1);
  });
  assert(w.trace(.5,25,.5,0,-1,0,40,0,hit));
  assert.equal(hit.id,2); assert.equal(hit.t,5);
  assert(w.trace(.5,12,.5,0,1,0,40,2,hit));
  assert.equal(hit.id,0); assert.equal(hit.t,8);
  assert(!w.trace(.5,2,.5,0,1,0,40,0,hit,true));
  assert(w.trace(.5,25,.5,0,-1,0,40,0,hit,true));
  assert.equal(hit.id,1);
});

test("Fresnel, reflection and refraction at the surface (including total reflection)",()=>{
  const a=[0,0,0];
  assert(fresnel(.10)>.5 && fresnel(1)<.025);
  reflect(.6,-.8,0,0,1,0,a);
  assert.deepEqual(a,[.6,.8,0]);
  assert(refract(.6,-.8,0,0,1,0,1/1.333,a));
  assert(a[0]<.6 && a[1]<-.8 && Math.abs(Math.hypot(...a)-1)<1e-9);
  assert(!refract(.9,-Math.sqrt(1-.9**2),0,0,1,0,1.333,a));
});

test("sun visibility casts a shadow, and the worker's buffer accumulates linear samples",()=>{
  const w=new TraceWorld(format), tr=new Tracer(w);
  plane(w);
  const light=tr.resolve(.5,5,.5,0,-1,0,30,null,false,0)[0];
  voxel(w,-1,-1,set=>set(15,2,15,1));
  voxel(w,-1,0,set=>set(15,2,0,1));
  const shadow=tr.resolve(.5,5,.5,0,-1,0,30,null,false,0)[0];
  assert(shadow<light*.5);
  const camera={eye:[2,5,3],forward:[0,-1,0],right:[1,0,0],up:[0,0,-1],
    scaleX:.65,scaleY:.40,person:null};
  const acc=new Float32Array(24*12*3), rgba=new Uint8ClampedArray(24*12*4);
  sampleFrame(tr,camera,24,12,0,acc,rgba,2);
  assert(rgba.every((v,i)=>i%4!==3 || v===255));
  assert(rgba.some((v,i)=>i%4!==3 && v>70));
  const prev=acc.reduce((a,b)=>a+b,0);
  sampleFrame(tr,camera,24,12,1,acc,rgba,2);
  assert(acc.reduce((a,b)=>a+b,0)>prev);
});

test("section masks ignore the halo, even at negative chunks",()=>{
  const data=new Uint8Array(48*S*S);
  data[1]=1;
  assert.deepEqual(sectionMask(data,-16,31,S,1,2),new Uint8Array([1,1,1]));
  data[18+1]=1;
  data[16*S*S+18+1]=2;
  assert.deepEqual(sectionMask(data,-16,31,S,1,2),new Uint8Array([5,3,1]));
});

test("interleaved workers produce the identical image with shared or transferred pixels",()=>{
  const w=new TraceWorld(format);
  plane(w);
  const tr=new Tracer(w);
  const camera={eye:[.5,5,.5],forward:[0,-1,0],right:[1,0,0],up:[0,0,-1],
    scaleX:.74,scaleY:.48,person:null};
  const width=31,height=17,count=7,bounces=4;
  const frame=new Uint8ClampedArray(width*height*4);
  const shared=new Uint8ClampedArray(new SharedArrayBuffer(frame.length));
  const copied=new Uint8ClampedArray(frame.length);
  const acc=new Float32Array(width*height*3);
  const lanes=Array.from({length:count},(_,lane)=>{
    const n=width*rowsInLane(height,lane,count);
    return [new Float32Array(n*3),new Float32Array(n*3),new Uint8ClampedArray(n*4)];
  });
  for(let sample=0;sample<3;sample++) {
    sampleFrame(tr,camera,width,height,sample,acc,frame,bounces);
    for(let lane=0;lane<count;lane++) {
      const [first,second,data]=lanes[lane], stride=width*4;
      sampleFrame(tr,camera,width,height,sample,first,shared,bounces,lane,count,true);
      sampleFrame(tr,camera,width,height,sample,second,data,bounces,lane,count,false);
      for(let dst=lane*stride,src=0;src<data.length;dst+=stride*count,src+=stride) {
        copied.set(data.subarray(src,src+stride),dst);
      }
    }
    assert.deepEqual(frame,new Uint8ClampedArray(shared));
    assert.deepEqual(frame,copied);
  }
});
