// World units are blocks. Position is the bottom-center of the capsule.
export const RADIUS = .31;
export const HEIGHT = 1.78;
const EPS = 1e-6;

const clamp = (v, min, max) => Math.min(max, Math.max(min, v));
const solid = (id, water) => id === undefined || (id !== 0 && id !== water);

export function collides(p, blockAt, water) {
  for (let z = Math.floor(p.z - RADIUS); z <= Math.floor(p.z + RADIUS); z++) {
    for (let x = Math.floor(p.x - RADIUS); x <= Math.floor(p.x + RADIUS); x++) {
      const dx = p.x - clamp(p.x, x, x + 1), dz = p.z - clamp(p.z, z, z + 1);
      if (dx*dx + dz*dz >= RADIUS*RADIUS - EPS) continue;
      // Use the rounded capsule ends, not a box the full height at all radii.
      const cap = RADIUS - Math.sqrt(Math.max(0, RADIUS*RADIUS - dx*dx - dz*dz));
      const lo = Math.floor(p.y + cap + EPS), hi = Math.floor(p.y + HEIGHT - cap - EPS);
      for (let y = lo; y <= hi; y++) if (solid(blockAt(x, y, z), water)) return true;
    }
  }
  return false;
}

function move(p, axis, distance, blockAt, water) {
  if (!distance) return true;
  const before = p[axis];
  p[axis] = before + distance;
  if (!collides(p, blockAt, water)) return true;
  // Clamp to first contact and let the other axes slide along the surface.
  let lo = 0, hi = 1;
  for (let i = 0; i < 9; i++) {
    const t = (lo + hi) / 2;
    p[axis] = before + t*distance;
    if (collides(p, blockAt, water)) hi = t;
    else lo = t;
  }
  p[axis] = before + lo*distance;
  return false;
}

export class Capsule {
  constructor(water) {
    this.water = water;
    this.pos = {x:0, y:0, z:0};
    this.vy = 0;
    this.flying = false;
    this.grounded = false;
    this.swimming = false;
  }
  teleport(position) {
    this.pos = {...position};
    this.vy = 0;
    this.grounded = false;
  }
  toggleFlight() {
    this.flying = !this.flying;
    this.vy = 0;
  }
  advance(elapsed, input, yaw, blockAt) {
    const dt = clamp(elapsed, 0, .08);
    const n = Math.max(1, Math.ceil(dt*120));
    const h = dt/n, p = this.pos, w = this.water;
    const d = Math.max(1, Math.hypot(input.side, input.forward));
    const vx = (Math.sin(yaw)*input.forward + Math.cos(yaw)*input.side)/d;
    const vz = (-Math.cos(yaw)*input.forward + Math.sin(yaw)*input.side)/d;
    for (let i = 0; i < n; i++) {
      this.swimming = !this.flying && blockAt(Math.floor(p.x), Math.floor(p.y+.65), Math.floor(p.z)) === w;
      const speed = this.flying ? (input.sprint ? 22 : 13) : this.swimming ? 3 : (input.sprint ? 7 : 4.7);
      this.grounded = !this.flying && collides({x:p.x, y:p.y-.025, z:p.z}, blockAt, w);
      if (this.flying) {
        this.vy = (Number(input.up) - Number(input.down)) * 9;
      } else if (this.swimming) {
        this.vy = input.up ? 3.6 : input.down ? -3 : Math.max(-1.2, this.vy - h*8);
      } else if (i === 0 && input.jump && this.grounded) {
        this.vy = 8.35;
        this.grounded = false;
      } else {
        this.vy = this.grounded && this.vy <= 0 ? -1 : Math.max(-45, this.vy - 25*h);
      }
      move(p, "x", vx*speed*h, blockAt, w);
      move(p, "z", vz*speed*h, blockAt, w);
      if (!move(p, "y", this.vy*h, blockAt, w)) this.vy = 0;
      p.y = Math.min(520, p.y);
    }
  }
}
