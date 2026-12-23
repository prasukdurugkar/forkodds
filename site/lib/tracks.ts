import { danger, history } from "../../web/src/desk.ts";
import { LEVELS, randomness, split, type Segment } from "../../web/src/odds.ts";
import type { Rules } from "../../web/src/desk.ts";

/**
 * Draws a forked test the way a bubble chamber shows particles: every track is a stretch of a
 * pretend day. The further right, the closer to losing the limit. Tracks fork at each danger
 * level, days that end well curl away, and days that lose the limit reach the right edge.
 */

export interface Track {
  segment: Segment;
  /** x and y in turn, a fixed distance apart, in a box that is 1 wide and 1 high. */
  points: Float32Array;
  /** When it starts to grow and when it has arrived, in seconds. */
  from: number;
  to: number;
}

export interface Picture {
  tracks: Track[];
  /** The tracks of the days that lost the limit. */
  lost: Track[];
  seconds: number;
}

const STAGE = 1.25;
const COLUMNS = LEVELS.length + 1;
/** Where the first track starts, and where the last ends. The rest is for the curls. */
const LEFT = 0.015;
const RIGHT = 0.955;

/** Keep trying until a few days, but not many, lose the limit. The page says that it does this. */
export function forked(rules: Rules, copies: number, seed: number, wanted: readonly [number, number] = [2, 7]): Segment[] {
  let best: Segment[] = [];
  for (let attempt = 0; attempt < 400; attempt++) {
    const segments: Segment[] = [];
    split(rules, copies, randomness(seed + attempt * 7919), segments);
    const losses = segments.filter(({ outcome }) => outcome === "lost").length;
    if (losses >= wanted[0] && losses <= wanted[1]) return segments;
    if (losses && !best.length) best = segments;
  }
  return best;
}

/** `shape` is the width of the box divided by its height, so that curls come out round. */
export function draw(segments: Segment[], shape: number, seed: number): Picture {
  const random = randomness(seed);
  const column = (RIGHT - LEFT) / COLUMNS;
  // In a picture that is not long, the columns are narrow, and the curls need more room than one.
  const room = Math.max(column, Math.min(0.32, 0.36 / shape));
  const between = (low: number, high: number) => low + (high - low) * random();
  const ends = new Map<number, { x: number; y: number }>();
  const tracks: Track[] = [];
  let first = 0;

  for (let stage = 0; stage < COLUMNS; stage++) {
    const here = segments.filter((segment) => segment.stage === stage);
    if (!here.length) break;
    const startOf = (segment: Segment) =>
      segment.parent === null ? { x: LEFT, y: 0.5 } : ends.get(segment.parent)!;
    const passed = here
      .filter(({ outcome }) => outcome !== "ended")
      .sort((a, b) => startOf(a).y - startOf(b).y);
    passed.forEach((segment, place) => {
      const even = (place + 0.5) / passed.length;
      // A picture that is not long opens slowly, like a bell. Otherwise it would look like a box.
      const spread = 0.84 * (shape < 1.4 ? Math.min(1, 0.55 + 0.2 * stage) : 1);
      const y = 0.5 + spread * (even - 0.5) + between(-0.18, 0.18) / Math.max(4, passed.length);
      ends.set(segment.id, { x: LEFT + column * (stage + 1), y });
    });

    for (const segment of here) {
      const start = startOf(segment);
      const from = first + between(0, STAGE * 0.45);
      const end = ends.get(segment.id);
      const points = end
        ? glide(start, end, shape, between(-0.02, 0.02))
        : curl(start, stage, reached(segment), shape, room, random);
      tracks.push({ segment, points, from, to: from + STAGE * (end ? 0.55 : between(0.5, 0.95)) });
    }
    first += STAGE;
  }
  return {
    tracks,
    lost: tracks.filter(({ segment }) => segment.outcome === "lost"),
    seconds: Math.max(0, ...tracks.map(({ to }) => to)),
  };
}

/** How near a day came to the next level before it ended well, from 0 to 1. */
export function reached(segment: Segment): number {
  const low = segment.stage === 0 ? 0 : LEVELS[segment.stage - 1]!;
  const high = LEVELS[segment.stage] ?? 1;
  let most = low;
  for (const day of history(segment.end).slice(history(segment.begin).length)) most = Math.max(most, danger(day));
  return Math.min(1, (most - low) / (high - low));
}

interface Place {
  x: number;
  y: number;
}

/** From one point to the next, as a part of the width. */
export const GAP = 0.0021;

function glide(a: Place, b: Place, shape: number, wobble: number): Float32Array {
  const length = Math.hypot(b.x - a.x, (b.y - a.y) / shape);
  const steps = Math.max(8, Math.round(length / GAP));
  const points = new Float32Array(steps * 2);
  const reach = (b.x - a.x) * 0.5;
  for (let i = 0; i < steps; i++) {
    const t = i / (steps - 1);
    const u = 1 - t;
    const bend = Math.sin(t * Math.PI) * wobble;
    points[2 * i] = u ** 3 * a.x + 3 * u * u * t * (a.x + reach) + 3 * u * t * t * (b.x - reach) + t ** 3 * b.x;
    points[2 * i + 1] = u ** 3 * a.y + 3 * u * u * t * a.y + 3 * u * t * t * b.y + t ** 3 * b.y + bend;
  }
  return points;
}

/** A track that loses its energy: it leaves the beam and winds up in a spiral. */
function curl(start: Place, stage: number, reached: number, shape: number, width: number, random: () => number): Float32Array {
  const straight = width * (0.12 + 0.3 * random() + 0.3 * reached);
  // Near the edge of the picture a track turns to the middle, so that it stays inside.
  const away = start.y - 0.5;
  const inwards = Math.abs(away) > 0.2;
  const side = (random() < 0.5 ? -1 : 1) * (inwards ? 0 : 1) || -Math.sign(away);
  const winding = width * (0.22 + 0.5 * random());
  const steps = Math.round((straight + winding) / GAP);
  const points = new Float32Array(steps * 2);
  // Inside a box as wide as it is high, so that the spiral stays round.
  let x = start.x;
  let y = start.y / shape;
  let heading = (random() - 0.5) * (stage === 0 ? 1.5 : 1.05);
  if (inwards) heading = side * (Math.abs(heading) * 1.25 - 0.12);
  const tightest = 1 / (width * (0.015 + 0.029 * random()));
  const turning = straight / (straight + winding);
  for (let i = 0; i < steps; i++) {
    points[2 * i] = x;
    points[2 * i + 1] = y * shape;
    const along = (i * GAP) / (straight + winding);
    const wound = Math.max(0, (along - turning) / (1 - turning));
    heading += side * (0.5 / width + (tightest - 0.5 / width) * wound ** 1.6) * GAP;
    x += Math.cos(heading) * GAP;
    y += Math.sin(heading) * GAP;
  }
  return points;
}

/** The whole way to a track, first stretch first. */
export function wayTo(track: Track, tracks: Track[]): Track[] {
  const byId = new Map(tracks.map((other) => [other.segment.id, other]));
  const way: Track[] = [];
  for (let at: Track | undefined = track; at; at = at.segment.parent === null ? undefined : byId.get(at.segment.parent)) {
    way.unshift(at);
  }
  return way;
}

/** The track that passes nearest to a point, if one is close enough. Distances are in heights. */
export function nearest(tracks: Track[], x: number, y: number, shape: number, limit: number): Track | null {
  let best: Track | null = null;
  let least = limit * limit;
  for (const track of tracks) {
    for (let i = 0; i < track.points.length; i += 6) {
      const across = (track.points[i]! - x) * shape;
      const down = track.points[i + 1]! - y;
      const far = across * across + down * down;
      if (far < least) {
        least = far;
        best = track;
      }
    }
  }
  return best;
}

