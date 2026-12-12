// CPU voxel path tracer. Coordinates are relative to the explorer's chunk origin.
const EPS = .0002;
const key = (x,z) => x*4_000_000+z;
const X = -.493, Y = .807, Z = -.326;
const SUNLEN = Math.hypot(X,Y,Z);
export const SUN = [X/SUNLEN,Y/SUNLEN,Z/SUNLEN];

export function sectionMask(data,min,max,side,pad,water) {
  const mask=new Uint8Array((max-min+1)/16);
  const plane=side*side;
  for (let section=0;section<mask.length;section++) {
    let bits=0;
    layer: for (let y=section*16;y<(section+1)*16;y++) {
      for (let z=0;z<16;z++) {
        const start=y*plane+(z+pad)*side+pad;
        for (let i=start;i<start+16;i++) {
          const b=data[i];
          bits|=b===0?1:b===water?2:4;
          if (bits===7) break layer;
        }
      }
    }
    mask[section]=bits;
  }
  return mask;
}

export class TraceWorld {
  constructor(format) {
    this.min = format.minY;
    this.max = format.maxY;
    this.water = format.water;
    this.side = format.size+2*format.halo;
    this.halo = format.halo;
    this.chunks = new Map();
    this.revision = 0;
    this.palette = format.palette.map(m => m.rgb.map(x => (x/255)**2.2));
  }
  add(cx,cz,data,mask=sectionMask(data,this.min,this.max,this.side,this.halo,this.water)) {
    this.chunks.set(key(cx,cz),{data,mask});
    this.revision++;
  }
  remove(cx,cz) {
    if (this.chunks.delete(key(cx,cz))) this.revision++;
  }
  cell(x,y,z) {
    if (y<this.min || y>this.max) return 0;
    const cx=Math.floor(x/16), cz=Math.floor(z/16), s=this.side, h=this.halo;
    const chunk=this.chunks.get(key(cx,cz));
    return chunk ? chunk.data[((y-this.min)*s+z-cz*16+h)*s+x-cx*16+h] : 0;
  }
  /** Return first cell of a different medium. Empty/unloaded sections are skipped. */
  trace(ox,oy,oz,dx,dy,dz,far,medium,hit,shadow=false) {
    const sx=dx>=0?1:-1, sy=dy>=0?1:-1, sz=dz>=0?1:-1;
    const rx=dx===0?Infinity:1/dx, ry=dy===0?Infinity:1/dy, rz=dz===0?Infinity:1/dz;
    const bit=shadow?3:medium===this.water?2:1;
    const side=this.side, pad=this.halo, water=this.water, min=this.min, max=this.max;
    const ax=Number(sx>0), ay=Number(sy>0), az=Number(sz>0);
    const stepx=Math.abs(rx),stepy=Math.abs(ry),stepz=Math.abs(rz);
    let t=0, axis=1, x=Math.floor(ox+dx*EPS), y=Math.floor(oy+dy*EPS), z=Math.floor(oz+dz*EPS);
    let tx=dx===0?Infinity:(x+ax-ox)*rx;
    let ty=dy===0?Infinity:(y+ay-oy)*ry;
    let tz=dz===0?Infinity:(z+az-oz)*rz;
    let pcx=Infinity, pcz=Infinity, chunk;
    for (let i=0;i<512 && t<far;i++) {
      if ((y>max && dy>=0) || (y<min && dy<=0)) return false;
      const cx=x>>4,cz=z>>4,cy=(y-min)>>4;
      if (cx!==pcx || cz!==pcz) {
        chunk=this.chunks.get(key(cx,cz)); pcx=cx; pcz=cz;
      }
      const section=chunk?.mask[cy] || 1;
      const skip=(section & ~bit)===0;
      if (!skip) {
        const b=chunk && y>=min && y<=max
          ? chunk.data[((y-min)*side+(z&15)+pad)*side+(x&15)+pad] : 0;
        if (b!==medium && (!shadow || (b!==0 && b!==water))) {
          hit.id=b; hit.t=t;
          hit.nx=axis===0?-sx:0; hit.ny=axis===1?-sy:0; hit.nz=axis===2?-sz:0;
          return true;
        }
        if (tx<ty && tx<tz) {t=tx;axis=0;}
        else if (ty<tz) {t=ty;axis=1;}
        else {t=tz;axis=2;}
        if (t>=far || !Number.isFinite(t)) return false;
        // Advance all tied axes at edges/corners. Reuse the cached crossing
        // times in occupied sections instead of dividing/flooring every voxel.
        if (tx<=t+1e-9) {x+=sx;tx+=stepx;}
        if (ty<=t+1e-9) {y+=sy;ty+=stepy;}
        if (tz<=t+1e-9) {z+=sz;tz+=stepz;}
      } else {
        const ex=dx===0?Infinity:((cx+ax)*16-ox)*rx;
        const ey=dy===0?Infinity:((cy+ay)*16+min-oy)*ry;
        const ez=dz===0?Infinity:((cz+az)*16-oz)*rz;
        if (ex<ey && ex<ez) {t=ex;axis=0;}
        else if (ey<ez) {t=ey;axis=1;}
        else {t=ez;axis=2;}
        if (t>=far || !Number.isFinite(t)) return false;
        x=Math.floor(ox+dx*(t+EPS));y=Math.floor(oy+dy*(t+EPS));z=Math.floor(oz+dz*(t+EPS));
        tx=dx===0?Infinity:(x+ax-ox)*rx;
        ty=dy===0?Infinity:(y+ay-oy)*ry;
        tz=dz===0?Infinity:(z+az-oz)*rz;
      }
    }
    return false;
  }
}

export function fresnel(cosine) { return .0204 + .9796*(1-cosine)**5; }
export function reflect(dx,dy,dz,nx,ny,nz,out) {
  const s=2*(dx*nx+dy*ny+dz*nz);
  out[0]=dx-s*nx; out[1]=dy-s*ny; out[2]=dz-s*nz;
}
export function refract(dx,dy,dz,nx,ny,nz,eta,out) {
  const c=Math.min(1,Math.max(0,-(dx*nx+dy*ny+dz*nz)));
  const k=1-eta*eta*(1-c*c);
  if (k<0) return false;
  const p=eta*c-Math.sqrt(k);
  out[0]=eta*dx+p*nx; out[1]=eta*dy+p*ny; out[2]=eta*dz+p*nz;
  return true;
}

function lerp(a,b,t) { return a+(b-a)*t; }

function sky(dx,dy,dz,out,sun=true) {
  const t=Math.sqrt(Math.max(0,dy));
  const l=dx*SUN[0]+dy*SUN[1]+dz*SUN[2];
  const glow=sun?Math.max(0,(l-.985)/.015)**8:0;
  const ground=1-.28*Math.min(1,Math.max(0,-dy*1.4));
  out[0]=lerp(.46,.11,t)*ground+6*glow;
  out[1]=lerp(.70,.36,t)*ground+4.2*glow;
  out[2]=lerp(.88,.71,t)*ground+2.4*glow;
}

function capsule(ox,oy,oz,dx,dy,dz,person,far,hit) {
  if (!person) return false;
  const [x,y,z,r,h]=person, qx=ox-x, qz=oz-z;
  const lo=y+r, hi=y+h-r;
  const a=dx*dx+dz*dz, b=qx*dx+qz*dz, c=qx*qx+qz*qz-r*r;
  let best=far, normalY=0, found=false, d=b*b-a*c;
  if (d>=0 && a>EPS) {
    const t=(-b-Math.sqrt(d))/a, yy=oy+t*dy;
    if (t>EPS && t<best && yy>=lo && yy<=hi) {best=t;found=true;}
  }
  for (let j=0;j<2;j++) {
    const sy=j===0?lo:hi, ry=oy-sy;
    const k=b+ry*dy, m=c+ry*ry;
    d=k*k-m;
    if (d<0) continue;
    const t=-k-Math.sqrt(d), yy=oy+t*dy;
    if (t>EPS && t<best && (j===0?yy<=lo:yy>=hi)) {best=t;normalY=(yy-sy)/r;found=true;}
  }
  if (!found) return false;
  hit.id=-1; hit.t=best; hit.nx=(qx+dx*best)/r; hit.ny=normalY; hit.nz=(qz+dz*best)/r;
  return true;
}

export class Tracer {
  constructor(world) {
    this.world=world; this.hit={}; this.shadow={}; this.tmp=[0,0,0]; this.rgb=[0,0,0];
    this.base=[1,.36,.071];
    this.rng=1;
  }
  random() {
    let a=this.rng;
    a^=a<<13; a^=a>>>17; a^=a<<5;
    this.rng=a;
    return (a>>>0)*2.3283064365386963e-10;
  }
  resolve(ox,oy,oz,dx,dy,dz,limit,person,underwater,maxBounces) {
    const world=this.world, wat=world.water, out=this.rgb, v=this.tmp, hit=this.hit;
    let r=0,g=0,b=0, tr=1,tg=1,tb=1, medium=underwater?wat:0;
    let maxDist=limit;
    for (let bounce=0;bounce<=maxBounces;bounce++) {
      const block=world.trace(ox,oy,oz,dx,dy,dz,maxDist,medium,hit);
      const personHit=capsule(ox,oy,oz,dx,dy,dz,person,block?hit.t:maxDist,hit);
      const missed=!block && !personHit;
      if (medium===wat) {
        const d=missed?maxDist:hit.t;
        const ar=Math.exp(-.212*d), ag=Math.exp(-.081*d), ab=Math.exp(-.044*d);
        r+=tr*(1-ar)*.019; g+=tg*(1-ag)*.129; b+=tb*(1-ab)*.17;
        tr*=ar; tg*=ag; tb*=ab;
      }
      if (missed) {
        sky(dx,dy,dz,v,bounce===0 || medium===0);
        r+=tr*v[0];g+=tg*v[1];b+=tb*v[2];break;
      }
      const {id,t,nx,ny,nz}=hit;
      const x=ox+t*dx, y=oy+t*dy, z=oz+t*dz;
      maxDist=Math.min(limit,46);
      if (id===wat || id===0) {
        // A stable, barely rippled interface. Reflections and transmission
        // share a single sample via Fresnel importance sampling.
        let wx=nx, wy=ny, wz=nz;
        if (ny!==0) {
          wx=.058*Math.sin(x*.93+z*.64)+.037*Math.cos(x*1.73-z*1.42);
          wz=.051*Math.cos(z*.82-x*.98)+.028*Math.sin(z*1.65+x*1.31);
          wy=ny*Math.sqrt(1-wx*wx-wz*wz);
          if (dx*wx+dy*wy+dz*wz>-.002) {wx=nx;wy=ny;wz=nz;}
        }
        const nd=Math.min(1,Math.max(0,-(dx*wx+dy*wy+dz*wz)));
        const f=fresnel(nd), chance=Math.max(.18,f);
        const transmission=refract(dx,dy,dz,wx,wy,wz,medium===wat?1.333:1/1.333,v);
        let stay=!transmission || this.random()<chance;
        if (!stay && (v[0]*nx+v[1]*ny+v[2]*nz)>=0) {
          stay=!refract(dx,dy,dz,nx,ny,nz,medium===wat?1.333:1/1.333,v);
        }
        if (stay) {
          reflect(dx,dy,dz,wx,wy,wz,v);
          if (v[0]*nx+v[1]*ny+v[2]*nz<=0) reflect(dx,dy,dz,nx,ny,nz,v);
        }
        const w=!transmission?1:stay?f/chance:(1-f)/Math.max(.00001,1-chance);
        tr*=w;tg*=w;tb*=w;
        if (bounce===maxBounces) {
          sky(...v,v);
          const k=stay && medium===0 ? 1:.27;
          r+=tr*v[0]*k;g+=tg*v[1]*k;b+=tb*v[2]*k;break;
        }
        const s=stay?EPS*4:-EPS*4;
        ox=x+nx*s;oy=y+ny*s;oz=z+nz*s;
        if (!stay) medium=id===wat?wat:0;
        dx=v[0];dy=v[1];dz=v[2];
        continue;
      }
      const mat=personHit?this.base:world.palette[id];
      if (!mat) break;
      const nd=nx*SUN[0]+ny*SUN[1]+nz*SUN[2];
      ox=x+nx*EPS*4;oy=y+ny*EPS*4;oz=z+nz*EPS*4;
      let direct=0;
      if (nd>0 && !world.trace(ox,oy,oz,...SUN,58,0,this.shadow,true) &&
        !capsule(ox,oy,oz,...SUN,person,58,this.shadow)) direct=nd*(medium===wat?.65:1.23);
      const ambient=ny>0?.072:ny===0?.052:.033;
      tr*=mat[0];tg*=mat[1];tb*=mat[2];
      r+=tr*(ambient+1.18*direct);g+=tg*(ambient+1.02*direct);b+=tb*(ambient+.80*direct);
      if (bounce===maxBounces) break;
      // Cosine-weighted diffuse sample in an axis-aligned voxel basis.
      const a=this.random()*Math.PI*2, z1=this.random(), s=Math.sqrt(z1), n=Math.sqrt(1-z1);
      const u=s*Math.cos(a), q=s*Math.sin(a);
      if (personHit) {
        const f=Math.hypot(nz,nx);
        if (f>EPS) {
          const tx=nz/f,tz=-nx/f;
          dx=tx*u+ny*tz*q+nx*n;dy=(nz*tx-nx*tz)*q+ny*n;dz=tz*u-ny*tx*q+nz*n;
        } else {dx=u;dy=ny*n;dz=q;}
      } else if (ny!==0) {dx=u;dy=ny*n;dz=q;}
      else if (nx!==0) {dx=nx*n;dy=u;dz=q;}
      else {dx=u;dy=q;dz=nz*n;}
    }
    out[0]=r;out[1]=g;out[2]=b;return out;
  }
}

const LUT=Uint8Array.from({length:4096},(_,i)=>{
  const t=i/1024, f=t/(t+.80);
  return Math.round(255*Math.sqrt(f)); // inexpensive display transform
});

export function rowsInLane(height,lane,count) {
  return Math.max(0,Math.ceil((height-lane)/count));
}

export function sampleFrame(tracer,cam,width,height,sample,acc,rgba,bounces=2,lane=0,count=1,shared=false) {
  const [x,y,z]=cam.eye, [fx,fy,fz]=cam.forward, [rx,ry,rz]=cam.right,[ux,uy,uz]=cam.up;
  const world=tracer.world, under=world.cell(Math.floor(x),Math.floor(y),Math.floor(z))===world.water;
  for (let j=lane,row=0;j<height;j+=count,row++) for (let k=0;k<width;k++) {
    const pixel=j*width+k, i=row*width+k, dst=(shared?pixel:i)*4;
    tracer.rng=(Math.imul(pixel+1,0x9e3779b1)^Math.imul(sample+1,0x85ebca77)) || 1;
    const p=(2*((k+tracer.random())/width)-1)*cam.scaleX;
    const q=(1-2*((j+tracer.random())/height))*cam.scaleY;
    let dx=fx+p*rx+q*ux, dy=fy+p*ry+q*uy, dz=fz+p*rz+q*uz;
    const norm=1/Math.sqrt(dx*dx+dy*dy+dz*dz);
    const rgb=tracer.resolve(x,y,z,dx*norm,dy*norm,dz*norm,82,cam.person,under,bounces);
    for (let c=0;c<3;c++) {
      const v=(acc[i*3+c]+=rgb[c])/(sample+1);
      rgba[dst+c]=LUT[Math.min(4095,Math.max(0,(v*1024)|0))];
    }
    rgba[dst+3]=255;
  }
}
