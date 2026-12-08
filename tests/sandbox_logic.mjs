import assert from "node:assert/strict";
import {test} from "node:test";
import {Capsule, collides} from "../worldlab/static/motion.mjs";
import {Chunk, meshChunk} from "../worldlab/static/voxel-mesh.mjs";

const idle = {side:0,forward:0,up:false,down:false,jump:false,sprint:false};
const floor = (x,y,z) => Number(y < 0);
const simulate = (actor, n, input, blockAt=floor) => {
  for (let i=0;i<n;i++) actor.advance(1/120,input,0,blockAt);
};

test("walk, jump and land again", () => {
  const p = new Capsule(3);
  p.teleport({x:.5,y:.01,z:.5});
  simulate(p,12,idle);
  assert(p.grounded);
  p.advance(1/120,{...idle,jump:true},0,floor);
  simulate(p,32,{...idle,forward:1});
  assert(p.pos.y > 1.2);
  assert(p.pos.z < -.5);
  simulate(p,100,idle);
  assert(p.grounded);
  assert(Math.abs(p.pos.y) < .005);
});

test("flight ascends, descends, and can't cross solid or unloaded columns", () => {
  const p = new Capsule(3);
  p.teleport({x:.5,y:.01,z:.5});
  const wall = (x,y,z) => x >= 3 ? undefined : y < 0 || (z === -2 && y < 4) ? 1 : 0;
  p.toggleFlight();
  simulate(p,100,{...idle,forward:1},wall);
  assert(p.pos.z > -.70);
  simulate(p,120,{...idle,up:true},wall);
  assert(p.pos.y > 8.7);
  simulate(p,120,{...idle,side:1,sprint:true},wall);
  assert(p.pos.x < 2.70);
  simulate(p,150,{...idle,down:true},wall);
  assert(p.pos.y > -.005);
  assert(!collides(p.pos,wall,3));
});

test("meshes solids and water separately, culling the neighbor seam even if it is only in the halo", () => {
  const format = {minY:0,maxY:1,size:2,halo:1,water:3};
  const data = new Uint8Array(2*4*4);
  const set = (x,y,z,id) => {data[(y*4+z+1)*4+x+1]=id;};
  set(1,0,0,1); // one solid just inside the chunk
  set(2,0,0,1); // adjoining solid just outside (only halo)
  set(0,0,0,3); // water adjoining the solid
  const chunk = new Chunk(-1,0,data,format);
  const mesh = meshChunk(chunk, [[0,0,0],[1,1,1],[],[0,.2,1]]);
  assert.equal(chunk.top(1,0),0);
  assert.equal(chunk.top(0,0),-1);
  assert.equal(mesh.land.index.length/6,5);
  assert.equal(mesh.water.index.length/6,5);
  // Check winding against the chosen normal for each face.
  for (const m of [mesh.land,mesh.water]) for (let i=0;i<m.position.length;i+=12) {
    const u = [0,1,2].map(a => m.position[i+3+a]-m.position[i+a]);
    const v = [0,1,2].map(a => m.position[i+6+a]-m.position[i+a]);
    const n = [u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];
    assert(n.every((a,j) => a===m.normal[i+j]));
  }
});
