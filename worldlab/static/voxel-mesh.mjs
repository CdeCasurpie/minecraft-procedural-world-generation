// Vertices are local to one chunk. The one-voxel halo culls faces at seams
// whether or not that neighboring chunk has been loaded by the browser.
const FACES = [
  [[-1,0,0], [[0,0,0],[0,0,1],[0,1,1],[0,1,0]]],
  [[ 1,0,0], [[1,0,0],[1,1,0],[1,1,1],[1,0,1]]],
  [[0,-1,0], [[0,0,0],[1,0,0],[1,0,1],[0,0,1]]],
  [[0, 1,0], [[0,1,0],[0,1,1],[1,1,1],[1,1,0]]],
  [[0,0,-1], [[0,0,0],[0,1,0],[1,1,0],[1,0,0]]],
  [[0,0, 1], [[0,0,1],[1,0,1],[1,1,1],[0,1,1]]],
];

export class Chunk {
  constructor(cx, cz, data, format) {
    const {size, halo, minY, maxY} = format;
    this.cx = cx;
    this.cz = cz;
    this.size = size;
    this.halo = halo;
    this.minY = minY;
    this.maxY = maxY;
    this.data = data;
    this.side = size + 2*halo;
    this.water = format.water;
    if (data.length !== this.side*this.side*(maxY-minY+1) || halo !== 1) {
      throw new Error("Formato de volumen no soportado");
    }
    this.tops = new Int16Array(size*size).fill(minY-1);
    for (let z = 0; z < size; z++) for (let x = 0; x < size; x++) {
      for (let y = maxY; y >= minY; y--) {
        const v = this.block(x, y, z);
        if (v !== 0 && v !== this.water) { this.tops[z*size+x] = y; break; }
      }
    }
  }
  block(x, y, z) {
    return y < this.minY || y > this.maxY ? 0
      : this.data[((y-this.minY)*this.side + z + this.halo)*this.side + x + this.halo];
  }
  top(x, z) { return this.tops[z*this.size+x]; }
}

export function meshChunk(chunk, palette) {
  const output = () => ({position:[], normal:[], color:[], index:[]});
  const land = output(), water = output();
  const {size, minY, maxY, water: waterId} = chunk;
  for (let y = minY; y <= maxY; y++) for (let z = 0; z < size; z++) for (let x = 0; x < size; x++) {
    const id = chunk.block(x,y,z);
    if (id === 0) continue;
    const liquid = id === waterId, mesh = liquid ? water : land;
    for (const [n, verts] of FACES) {
      const q = chunk.block(x+n[0], y+n[1], z+n[2]);
      if (liquid ? q !== 0 : q !== 0 && q !== waterId) continue;
      const i = mesh.position.length/3;
      const color = palette[id];
      for (const [dx,dy,dz] of verts) {
        mesh.position.push(x+dx, y+dy, z+dz);
        mesh.normal.push(...n);
        mesh.color.push(...color);
      }
      mesh.index.push(i,i+1,i+2,i,i+2,i+3);
    }
  }
  return {land, water};
}
