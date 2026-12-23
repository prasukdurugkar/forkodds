import { randomness, type Segment } from "../../web/src/odds.ts";
import { reached } from "./tracks.ts";

/**
 * The picture at the top of the home page: a forked test that flies through space. All days start
 * at the robot. The further along x, the closer to losing the limit. Days fork at each danger
 * level, those that end well wind up in a spiral, and those that lose the limit get to the end.
 *
 * Lengths are in heights of the picture. The robot is at 0, x goes to the right, y goes up, and z
 * comes towards the viewer.
 */

export interface Line {
  id: number;
  segment: Segment;
  /** x, y and z in turn. */
  points: Float32Array;
  length: number;
  /** When it starts to grow and when it has arrived, in seconds. */
  from: number;
  to: number;
}

export interface Space {
  lines: Line[];
  lost: Line[];
  /** The whole way of each lost day, first stretch first. */
  ways: Line[][];
  /** When all lines are drawn, and when the losses have been followed back to the robot. */
  drawn: number;
  seconds: number;
  /** For the graphics card: `LINE` numbers for each corner, and `DOT` for each star and saved day. */
  corners: Float32Array;
  triangles: Uint32Array;
  dots: Float32Array;
}

export const LINE = [3, 3, 1, 1, 1, 1, 1, 1];
export const DOT = [3, 1, 1, 1, 1, 1, 1];
const NEVER = 1e6;
const STAGES = 5;
const STAGE = 1.15;
const BACK = 1.1;
const STARS = 520;
/** How wide the beam of days is at each level. */
const WIDE = [0.17, 0.26, 0.31, 0.33, 0.31];

/** Where the viewer stands: a little to the right, so that the lines come nearer on their way. */
export const SIDE = -0.34;
export const UP = 0.07;
const FAR = 2.3;

type V = [number, number, number];
const TURN = Math.PI * 2;

/** `reach` is how far to the right the last days end, as it is seen. */
export function space(segments: Segment[], reach: number, seed: number): Space {
  const random = randomness(seed);
  const between = (low: number, high: number) => low + (high - low) * random();
  // Where a loss must be, so that it is seen at the right edge however near it is.
  const last = (z: number) =>
    (reach * (FAR - z * Math.cos(SIDE)) - z * Math.sin(SIDE) * FAR) / (FAR * Math.cos(SIDE) - reach * Math.sin(SIDE));
  const run = last(0);
  const column = run / STAGES;
  const angles = new Map<number, number>();
  const lines = new Map<number, Line>();
  const endOf = (line: Line): V => [line.points.at(-3)!, line.points.at(-2)!, line.points.at(-1)!];

  for (let stage = 0; stage < STAGES; stage++) {
    const here = segments.filter((segment) => segment.stage === stage);
    const ends = new Map<number, V>();
    // Copies of the same day stay side by side, so that the forks can be seen.
    const passed = here
      .filter(({ outcome }) => outcome !== "ended")
      .sort((a, b) => (angles.get(a.parent ?? -1) ?? 0) - (angles.get(b.parent ?? -1) ?? 0));
    passed.forEach((segment, place) => {
      const wide = WIDE[stage]!;
      const x = column * (stage + 1);
      if (segment.outcome === "lost") {
        const y = passed.length > 1 ? wide * (1 - (2 * place) / (passed.length - 1)) : wide * 0.4;
        const z = between(-0.06, 0.06);
        ends.set(segment.id, [last(z), y, z]);
        return;
      }
      const angle = ((place + between(0.2, 0.8)) / passed.length) * TURN;
      const far = wide * Math.sqrt(between(0.22, 1));
      angles.set(segment.id, angle);
      ends.set(segment.id, [x + between(-0.05, 0.05) * column, Math.sin(angle) * far, Math.cos(angle) * far]);
    });
    for (const segment of here) {
      const parent = segment.parent === null ? undefined : lines.get(segment.parent);
      const start: V = parent ? endOf(parent) : [0, 0, 0];
      const end = ends.get(segment.id);
      const points = end ? glide(start, end) : curl(start, stage, reached(segment), column, random);
      let length = 0;
      for (let i = 3; i < points.length; i += 3) {
        length += Math.hypot(points[i]! - points[i - 3]!, points[i + 1]! - points[i - 2]!, points[i + 2]! - points[i - 1]!);
      }
      const from = parent ? Math.max(parent.to, stage * STAGE + between(0, 0.4)) : between(0, 0.4);
      const to = from + STAGE * (end ? 0.6 : between(0.6, 1.1));
      lines.set(segment.id, { id: segment.id, segment, points, length, from, to });
    }
  }

  const all = [...lines.values()];
  const lost = all.filter(({ segment }) => segment.outcome === "lost");
  const ways = lost.map((line) => wayTo(line, lines));
  const drawn = Math.max(0, ...all.map(({ to }) => to));
  return { lines: all, lost, ways, drawn, seconds: drawn + BACK, ...forCard(all, ways, drawn, random) };
}

/** The whole way to a line, first stretch first. */
export function wayTo(line: Line, lines: Map<number, Line>): Line[] {
  const way: Line[] = [];
  for (let at: Line | undefined = line; at; at = at.segment.parent === null ? undefined : lines.get(at.segment.parent)) {
    way.unshift(at);
  }
  return way;
}

function glide(a: V, b: V): Float32Array {
  const steps = 30;
  const points = new Float32Array(steps * 3);
  const reach = (b[0] - a[0]) * 0.5;
  for (let i = 0; i < steps; i++) {
    const t = i / (steps - 1);
    const u = 1 - t;
    const [near, far] = [u ** 3 + 3 * u * u * t, 3 * u * t * t + t ** 3];
    points[3 * i] = a[0] * near + b[0] * far + reach * (3 * u * u * t - 3 * u * t * t);
    points[3 * i + 1] = a[1] * near + b[1] * far;
    points[3 * i + 2] = a[2] * near + b[2] * far;
  }
  return points;
}

/** A day that ends well: it leaves the beam and winds up in a spiral, on a plane of its own. */
function curl(start: V, stage: number, near: number, column: number, random: () => number): Float32Array {
  const size = Math.min(column, 0.5) * (1 - 0.09 * stage);
  const straight = size * (0.3 + 0.45 * random() + 0.45 * near);
  const winding = size * (0.45 + 1.05 * random());
  // Outwards from the middle of the beam, but mostly forwards.
  const angle = stage === 0 ? random() * TURN : Math.atan2(start[1], start[2]) + (random() - 0.5) * 2.6;
  const open = (stage === 0 ? 0.75 : 0.55) * random();
  const ahead: V = [Math.cos(open), Math.sin(open) * Math.sin(angle), Math.sin(open) * Math.cos(angle)];
  const turn = random() * TURN;
  const out: V = [0, Math.sin(turn), Math.cos(turn)];
  const lean = out[1] * ahead[1] + out[2] * ahead[2];
  const across = [0, 1, 2].map((axis) => out[axis]! - lean * ahead[axis]!) as V;
  const long = Math.hypot(...across);

  const steps = 62;
  const step = (straight + winding) / (steps - 1);
  const tightest = 1 / (0.012 + 0.022 * random());
  const turning = straight / (straight + winding);
  const points = new Float32Array(steps * 3);
  let [x, y, heading] = [0, 0, 0];
  for (let i = 0; i < steps; i++) {
    for (let axis = 0; axis < 3; axis++) {
      points[3 * i + axis] = start[axis]! + x * ahead[axis]! + (y * across[axis]!) / long;
    }
    const wound = Math.max(0, (i / (steps - 1) - turning) / (1 - turning));
    heading += (0.9 + (tightest - 0.9) * wound ** 1.7) * step;
    x += Math.cos(heading) * step;
    y += Math.sin(heading) * step;
  }
  return points;
}

/** Every line becomes a thin ribbon of triangles, which the graphics card turns to the viewer. */
function forCard(lines: Line[], ways: Line[][], drawn: number, random: () => number): Pick<Space, "corners" | "triangles" | "dots"> {
  // When the search back from a loss comes to the end and to the start of each stretch.
  const back = new Map<Line, [number, number]>();
  for (const way of ways) {
    const whole = way.reduce((sum, { length }) => sum + length, 0);
    let left = whole;
    for (const line of [...way].reverse()) {
      const at = (part: number) => drawn + BACK * (1 - part / whole);
      if (!back.has(line)) back.set(line, [at(left), at(left - line.length)]);
      left -= line.length;
    }
  }

  const corners: number[] = [];
  const triangles: number[] = [];
  const depth = ({ points }: Line) => points.at(-1)!;
  const order = [...lines].sort((a, b) => Number(back.has(a)) - Number(back.has(b)) || depth(a) - depth(b));
  for (const line of order) {
    const { points, from, to, id, segment } = line;
    const steps = points.length / 3;
    const first = corners.length / 12;
    const ended = segment.outcome === "ended";
    const wide = segment.outcome === "lost" ? 3.6 : (ended ? 1.3 : 2) + segment.stage * 0.2;
    const red = back.get(line);
    for (let i = 0; i < steps; i++) {
      const t = i / (steps - 1);
      const [a, b] = [3 * Math.max(0, i - 1), 3 * Math.min(steps - 1, i + 1)];
      const when = from + (to - from) * (1 - (1 - t) ** (1 / 1.7));
      const turnsRed = segment.outcome === "lost" ? 0 : red ? red[1] + (red[0] - red[1]) * t : NEVER;
      const light = ended ? (segment.stage ? 0.85 : 0.7) * (1 - 0.55 * t) : 0.95;
      for (const side of [-1, 1]) {
        corners.push(
          points[3 * i]!, points[3 * i + 1]!, points[3 * i + 2]!,
          points[b]! - points[a]!, points[b + 1]! - points[a + 1]!, points[b + 2]! - points[a + 2]!,
          side * wide * (ended ? 1 - 0.45 * t : 1), when, turnsRed, segment.stage, light, id,
        );
      }
      if (i) {
        const corner = first + i * 2;
        triangles.push(corner - 2, corner - 1, corner, corner - 1, corner + 1, corner);
      }
    }
  }

  const dots: number[] = [];
  for (let i = 0; i < STARS; i++) {
    const deep = random() ** 2;
    dots.push(random(), random(), 0.25 + 0.75 * deep, 0, 1.6 + 2.6 * deep, 0, NEVER, -1, random() * TURN);
  }
  for (const line of order) {
    if (line.segment.outcome !== "forked") continue;
    const [x, y, z] = line.points.slice(-3);
    dots.push(x!, y!, z!, 1, 8, line.to, back.get(line)?.[0] ?? NEVER, line.id, 0);
  }
  return { corners: new Float32Array(corners), triangles: new Uint32Array(triangles), dots: new Float32Array(dots) };
}

export interface Eye {
  /** How far the beam is turned around itself, and the viewer to the side and up. */
  roll: number;
  side: number;
  up: number;
}

/** Where a point is seen, in heights of the picture from the robot, and how near. The shaders do the same. */
export function seen(x: number, y: number, z: number, { roll, side, up }: Eye): V {
  const y1 = y * Math.cos(roll) - z * Math.sin(roll);
  const z1 = y * Math.sin(roll) + z * Math.cos(roll);
  const x2 = x * Math.cos(side) + z1 * Math.sin(side);
  const z2 = z1 * Math.cos(side) - x * Math.sin(side);
  const near = FAR / (FAR - (y1 * Math.sin(up) + z2 * Math.cos(up)));
  return [x2 * near, (y1 * Math.cos(up) - z2 * Math.sin(up)) * near, near];
}

const SEEN = `
uniform vec3 eye;
uniform vec2 size, robot;
uniform float unit;
vec3 seen(vec3 p) {
  float y = p.y * cos(eye.x) - p.z * sin(eye.x), z = p.y * sin(eye.x) + p.z * cos(eye.x);
  float x = p.x * cos(eye.y) + z * sin(eye.y);
  z = z * cos(eye.y) - p.x * sin(eye.y);
  float near = ${FAR} / (${FAR} - (y * sin(eye.z) + z * cos(eye.z)));
  return vec3(x * near, (y * cos(eye.z) - z * sin(eye.z)) * near, near);
}
vec4 put(vec2 at) {
  vec2 part = (robot + vec2(at.x, -at.y) * unit) / size;
  return vec4(part.x * 2.0 - 1.0, 1.0 - part.y * 2.0, 0.0, 1.0);
}`;

export const LINES: [string, string] = [
  `#version 300 es
precision highp float;
layout(location=0) in vec3 at;
layout(location=1) in vec3 way;
layout(location=2) in float wide;
layout(location=3) in float when;
layout(location=4) in float back;
layout(location=5) in float stage;
layout(location=6) in float light;
layout(location=7) in float id;
uniform float seconds, dense, small;
uniform float picked[6];
out float edge, inside, begun, bright, chosen, red;
flat out int which;
${SEEN}
void main() {
  vec3 here = seen(at), there = seen(at + normalize(way) * 0.004);
  vec2 along = there.xy - here.xy;
  vec2 across = normalize(vec2(-along.y, along.x) + vec2(1e-7, 0.0));
  chosen = 0.0;
  for (int i = 0; i < 6; i++) if (abs(picked[i] - id) < 0.5) chosen = 1.0;
  red = step(back, seconds);
  float thick = max(max(abs(wide), red * 3.6), chosen * 4.6) * dense * small * pow(here.z, 1.6) * 0.5;
  inside = thick;
  edge = sign(wide) * (thick + 1.0);
  gl_Position = put(here.xy + across * edge / unit);
  begun = when;
  which = int(stage + 0.5);
  // What is far away is darker, and what leaves the picture fades out.
  bright = light * clamp((here.z - 0.72) * 2.6, 0.3, 1.0) * (1.0 - smoothstep(0.34, 0.56, here.y)) * (1.0 - smoothstep(0.44, 0.66, -here.y));
  bright = max(bright, max(red, chosen) * 0.98);
}`,
  `#version 300 es
precision highp float;
in float edge, inside, begun, bright, chosen, red;
flat in int which;
uniform float seconds, whole, any, still;
uniform vec3 colours[6];
out vec4 colour;
void main() {
  float age = seconds - begun;
  if (age < 0.0) discard;
  float solid = clamp(inside + 0.5 - abs(edge), 0.0, 1.0);
  float tip = still > 0.5 ? 0.0 : exp(-age * 7.0);
  // Every few seconds, a new day runs through all the lines.
  float wave = still > 0.5 || seconds < whole ? 0.0 : exp(-mod(seconds - whole - begun, 9.0) * 5.0) * step(begun, seconds - whole);
  vec3 c = red > 0.5 ? colours[5] : colours[which];
  // "any" is 1 if a day is picked, and 2 if that day lost the limit.
  if (chosen > 0.5) c = any > 1.5 ? colours[5] : vec3(1.0);
  c = mix(c, vec3(1.0), max(tip * 0.85, wave * 0.6));
  float power = max(bright, max(tip, wave * 0.8));
  if (any > 0.5 && chosen < 0.5) power *= 0.16;
  colour = vec4(c * power, power) * solid;
}`,
];

export const DOTS: [string, string] = [
  `#version 300 es
precision highp float;
layout(location=0) in vec3 at;
layout(location=1) in float kind;
layout(location=2) in float large;
layout(location=3) in float when;
layout(location=4) in float back;
layout(location=5) in float id;
layout(location=6) in float angle;
uniform float seconds, dense, any, small, still;
uniform float picked[6];
out float shape, red, turn, power, box;
${SEEN}
void main() {
  shape = kind;
  turn = angle;
  red = step(back, seconds);
  if (kind < 0.5) {
    // Stars. The nearer ones move more when the viewer leans, and all drift by slowly.
    float x = fract(at.x - seconds * 0.0022 * at.z + (eye.y - ${SIDE.toFixed(2)}) * 0.32 * at.z);
    float y = fract(at.y + (eye.z - ${UP.toFixed(2)}) * 0.32 * at.z);
    gl_Position = vec4(x * 2.0 - 1.0, 1.0 - y * 2.0, 0.0, 1.0);
    gl_PointSize = large * dense;
    power = (0.25 + 0.6 * at.z) * (still > 0.5 ? 0.85 : 0.75 + 0.25 * sin(seconds * 1.4 + angle));
    return;
  }
  vec3 here = seen(at);
  float chosen = 0.0;
  for (int i = 0; i < 6; i++) if (abs(picked[i] - id) < 0.5) chosen = 1.0;
  float age = clamp((seconds - when) / 0.3, 0.0, 1.0);
  box = kind > 1.5 ? large : (red > 0.5 || chosen > 0.5 ? large * 1.9 : large);
  box *= dense * small * pow(here.z, 1.6) * (1.0 - pow(1.0 - age, 3.0));
  gl_Position = put(here.xy);
  gl_PointSize = box * 2.6;
  power = any > 0.5 && chosen < 0.5 ? 0.0 : 1.0;
}`,
  `#version 300 es
precision highp float;
in float shape, red, turn, power, box;
uniform vec3 colours[6];
uniform vec3 ground;
out vec4 colour;
float inBox(vec2 p, vec2 half_, float round_) {
  vec2 q = abs(p) - half_ + round_;
  return clamp(0.5 - (length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - round_), 0.0, 1.0);
}
void main() {
  vec2 p = gl_PointCoord * 2.0 - 1.0;
  if (shape < 0.5) {
    float a = pow(max(0.0, 1.0 - length(p)), 1.4) * power;
    colour = vec4(vec3(0.82, 0.89, 1.0) * a, a);
    return;
  }
  if (power < 0.01 || box < 0.5) discard;
  vec3 mark = red > 0.5 ? colours[5] : vec3(1.0);
  // A little light around it.
  float halo = pow(max(0.0, 1.0 - length(p)), 2.0) * 0.4;
  vec2 q = p * box * 1.3;
  vec3 c;
  float a;
  if (shape < 1.5) {
    a = inBox(q, vec2(box * 0.5), box * 0.13);
    c = mix(vec3(1.0), ground, inBox(q, vec2(box * 0.5 - max(1.2, box * 0.17)), box * 0.06));
    if (red > 0.5) c = mix(c, colours[5], clamp(box * 0.19 - length(q) + 0.5, 0.0, 1.0));
  } else {
    q = mat2(cos(turn), -sin(turn), sin(turn), cos(turn)) * q;
    a = inBox(q, vec2(box * 0.5, box * 0.31), box * 0.14);
    c = mix(vec3(1.0), red > 0.5 ? colours[5] : colours[3], inBox(q, vec2(box * 0.5 - 2.0, box * 0.31 - 2.0), box * 0.08));
  }
  colour = vec4(c * a + mark * halo * (1.0 - a), a);
}`,
];
