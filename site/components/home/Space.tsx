"use client";

import { ArrowClockwiseIcon } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { rupees } from "@sim/words.ts";
import { DOT, DOTS, LINE, LINES, seen, SIDE, space, UP, wayTo, type Eye, type Line, type Space as Picture } from "@/lib/space";
import { forked } from "@/lib/tracks";
import { CAREFUL, Chamber, tell } from "../Chamber";
import { DayDialog, type DayDialogHandle } from "../DayDialog";
import { Robot } from "../Robot";
import styles from "./Space.module.css";

/** One colour for each step on the way to a loss, and the last for the loss. */
const COLOURS = ["#56709f", "#dbe5f8", "#3f8cff", "#ffc53d", "#f7a3b8", "#ff2f63"];
const GROUND = "#080c16";
/** How many days start at each level. A phone has less room. */
const COPIES = 150;
const FEWER = 70;
/** How fast the later refunds travel, in heights of the picture per second. */
const SPEED = 0.42;
const EVERY = 9;

const numbers = (colour: string) => [1, 3, 5].map((at) => parseInt(colour.slice(at, at + 2), 16) / 255);

/** Everything that talks to the graphics card. It is null if there is none that can do this. */
function card(canvas: HTMLCanvasElement) {
  const gl = canvas.getContext("webgl2", { antialias: false });
  if (!gl) return null;
  const program = (sources: [string, string]) => {
    const made = gl.createProgram();
    sources.forEach((source, place) => {
      const shader = gl.createShader(place ? gl.FRAGMENT_SHADER : gl.VERTEX_SHADER)!;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(made, shader);
    });
    gl.linkProgram(made);
    return gl.getProgramParameter(made, gl.LINK_STATUS) ? made : null;
  };
  const programs = { lines: program(LINES), dots: program(DOTS) };
  if (!programs.lines || !programs.dots) return null;

  /** A list of corners or dots, of which each has parts of so many numbers. */
  const list = (parts: number[]) => {
    const array = gl.createVertexArray();
    const buffer = gl.createBuffer();
    gl.bindVertexArray(array);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    const all = parts.reduce((sum, part) => sum + part, 0);
    let before = 0;
    parts.forEach((part, place) => {
      gl.enableVertexAttribArray(place);
      gl.vertexAttribPointer(place, part, gl.FLOAT, false, all * 4, before * 4);
      before += part;
    });
    return { array, buffer, all };
  };
  const lines = list(LINE);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  const dots = list(DOT);
  const notes = list(DOT);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

  const places = new Map<string, WebGLUniformLocation | null>();
  const at = (made: WebGLProgram, name: string) => {
    const key = `${made === programs.lines} ${name}`;
    if (!places.has(key)) places.set(key, gl.getUniformLocation(made, name));
    return places.get(key)!;
  };
  let count = { triangles: 0, dots: 0 };
  return {
    load({ corners, triangles, dots: numbersOfDots }: Picture) {
      gl.bindVertexArray(lines.array);
      gl.bindBuffer(gl.ARRAY_BUFFER, lines.buffer);
      gl.bufferData(gl.ARRAY_BUFFER, corners, gl.STATIC_DRAW);
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, triangles, gl.STATIC_DRAW);
      gl.bindBuffer(gl.ARRAY_BUFFER, dots.buffer);
      gl.bufferData(gl.ARRAY_BUFFER, numbersOfDots, gl.STATIC_DRAW);
      count = { triangles: triangles.length, dots: numbersOfDots.length / dots.all };
    },
    draw(values: Record<string, number | number[]>, picked: number[], riding: number[]) {
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      for (const made of [programs.lines!, programs.dots!]) {
        gl.useProgram(made);
        for (const [name, value] of Object.entries(values)) {
          if (typeof value === "number") gl.uniform1f(at(made, name), value);
          else if (value.length === 2) gl.uniform2fv(at(made, name), value);
          else gl.uniform3fv(at(made, name), value);
        }
        gl.uniform1fv(at(made, "picked"), Array.from({ length: 6 }, (_, place) => picked[place] ?? -9));
        if (made === programs.lines) {
          gl.bindVertexArray(lines.array);
          gl.drawElements(gl.TRIANGLES, count.triangles, gl.UNSIGNED_INT, 0);
          continue;
        }
        gl.bindVertexArray(dots.array);
        gl.drawArrays(gl.POINTS, 0, count.dots);
        if (!riding.length) continue;
        gl.bindVertexArray(notes.array);
        gl.bindBuffer(gl.ARRAY_BUFFER, notes.buffer);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(riding), gl.DYNAMIC_DRAW);
        gl.drawArrays(gl.POINTS, 0, riding.length / notes.all);
      }
    },
  };
}

/** Pretend days that fork through space, played while you look. The pointer turns the picture, and picks a day. */
export function Space() {
  const frame = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const start = useRef<HTMLDivElement>(null);
  const story = useRef<DayDialogHandle>(null);
  const rings = useRef<(HTMLElement | null)[]>([]);
  const tip = useRef<HTMLParagraphElement>(null);
  const focused = useRef<Line | null>(null);
  const [seed, setSeed] = useState(11);
  const [lost, setLost] = useState<Line[]>([]);
  const [done, setDone] = useState(false);
  const [near, setNear] = useState<Line | null>(null);
  const [plain, setPlain] = useState(false);

  useEffect(() => {
    if (plain) return;
    const box = frame.current!;
    const hero = box.closest("section")!;
    const sheet = canvas.current!;
    const paint = card(sheet);
    if (!paint) {
      setPlain(true);
      return;
    }
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const segments = forked(CAREFUL, hero.clientWidth < 700 ? FEWER : COPIES, seed, hero.clientWidth < 700 ? [2, 4] : [2, 6]);
    const middle: Eye = { roll: 0, side: SIDE, up: UP };
    // It starts from the side and turns to the front, while the lines grow.
    let eye: Eye = still ? middle : { roll: -0.5, side: -0.78, up: 0.24 };
    let lean = { side: 0, up: 0 };
    let picture: Picture | null = null;
    let byId = new Map<number, Line>();
    let riders: { way: Line[]; length: number; red: boolean }[] = [];
    let where = { width: 1, height: 1, x: 0, y: 0, unit: 1, dense: 1 };
    let pointer: { x: number; y: number } | null = null;
    let chosen: Line | null = null;
    let seconds = 0;
    let frameId = 0;
    let last = 0;
    let visible = true;
    let finished = false;
    setDone(false);

    const put = (element: HTMLElement | null | undefined, x: number, y: number) => {
      if (element) element.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    };
    const onPage = (x: number, y: number, z: number): [number, number] => {
      const at = seen(x, y, z, eye);
      return [where.x + at[0] * where.unit, where.y - at[1] * where.unit];
    };

    /** Refunds that ride along the lines, once all is drawn. */
    const notes = (): number[] => {
      const later = seconds - (picture?.seconds ?? Infinity);
      if (still || later < 0 || chosen) return [];
      return riders.flatMap(({ way, length, red }, place) => {
        const wait = (((place * 5) % riders.length) * EVERY) / riders.length;
        const part = (((later - wait) % EVERY) * SPEED) / length;
        if (later < wait || part >= 1) return [];
        let left = part * length;
        let line = way[0]!;
        for (line of way) {
          if (left < line.length) break;
          left -= line.length;
        }
        const all = line.points.length / 3;
        const at = Math.min(0.9999, left / line.length) * (all - 1);
        const i = 3 * Math.floor(at);
        const rest = at % 1;
        const point = [0, 1, 2].map((axis) => line.points[i + axis]! * (1 - rest) + line.points[i + 3 + axis]! * rest);
        const [a, b] = [onPage(point[0]!, point[1]!, point[2]!), onPage(line.points[i + 3]!, line.points[i + 4]!, line.points[i + 5]!)];
        const large = 17 * Math.min(1, part * 14, (1 - part) * 8);
        return [point[0]!, point[1]!, point[2]!, 2, large, 0, red ? 0 : 1e6, -1, -Math.atan2(b[1] - a[1], b[0] - a[0])];
      });
    };

    /** The day nearest to the pointer, if one is near. */
    const nearest = (): Line | null => {
      if (!pointer || !picture || !finished) return null;
      let best: Line | null = null;
      let least = 15;
      for (const line of picture.lines) {
        const { points } = line;
        for (let i = 0; i < points.length; i += 6) {
          const [x, y] = onPage(points[i]!, points[i + 1]!, points[i + 2]!);
          const far = Math.hypot(x - pointer.x, y - pointer.y) * (line.segment.outcome === "lost" ? 0.5 : 1);
          if (far < least) {
            least = far;
            best = line;
          }
        }
      }
      return best;
    };

    const show = () => {
      if (!picture) return;
      const found = focused.current ?? nearest();
      if (found !== chosen) {
        chosen = found;
        setNear(found);
      }
      const picked = chosen ? wayTo(chosen, byId).map(({ id }) => id) : [];
      const { width, height, x, y, unit, dense } = where;
      paint.draw(
        {
          eye: [eye.roll, eye.side, eye.up],
          size: [width * dense, height * dense],
          robot: [x * dense, y * dense],
          unit: unit * dense,
          dense,
          small: width < 700 ? 0.7 : 1,
          seconds: still ? 1e5 : seconds,
          whole: picture.seconds,
          still: still ? 1 : 0,
          any: chosen ? (chosen.segment.outcome === "lost" ? 2 : 1) : 0,
          colours: COLOURS.flatMap(numbers),
          ground: numbers(GROUND),
        },
        picked,
        notes(),
      );
      picture.lost.forEach(({ points }, place) =>
        put(rings.current[place], ...onPage(points.at(-3)!, points.at(-2)!, points.at(-1)!)),
      );
      if (pointer) put(tip.current, Math.min(Math.max(pointer.x, 145), where.width - 145), pointer.y);
    };

    const tick = (now: number) => {
      // After a pause in the background, it goes on where it stopped.
      const step = Math.min(0.05, (now - (last || now)) / 1000);
      last = now;
      seconds += step;
      if (!finished && picture && seconds >= picture.seconds) {
        finished = true;
        setDone(true);
      }
      // It stands nearly still while somebody reads a day.
      const calm = chosen ? 0 : 1;
      const slow = Math.min(1, step * (seconds < 5 ? 0.9 : 2.6));
      eye = {
        roll: eye.roll + (0.17 * Math.sin(seconds * 0.2) - eye.roll) * slow * calm,
        side: eye.side + (SIDE + lean.side - eye.side) * slow * calm,
        up: eye.up + (UP + lean.up - eye.up) * slow * calm,
      };
      show();
      frameId = visible ? requestAnimationFrame(tick) : 0;
    };

    const size = () => {
      const outer = hero.getBoundingClientRect();
      const inner = box.getBoundingClientRect();
      const robot = start.current!.getBoundingClientRect();
      if (!outer.width || !inner.height) return;
      const dense = Math.min(devicePixelRatio || 1, 2);
      sheet.width = Math.round(outer.width * dense);
      sheet.height = Math.round(outer.height * dense);
      const x = robot.right - outer.left + (outer.width < 700 ? 14 : 26);
      where = { width: outer.width, height: outer.height, x, y: inner.top - outer.top + inner.height / 2, unit: inner.height, dense };
      picture = space(segments, (outer.width * (outer.width < 700 ? 0.88 : 0.91) - x) / inner.height, seed);
      byId = new Map(picture.lines.map((line) => [line.id, line]));
      const ends = picture.lines.filter(({ segment }) => segment.outcome === "ended" && segment.stage > 0);
      riders = [...ends.filter((_, place) => place % Math.ceil(ends.length / 16) === 0), ...picture.lost].map((line) => {
        const way = wayTo(line, byId);
        return { way, length: way.reduce((sum, each) => sum + each.length, 0), red: line.segment.outcome === "lost" };
      });
      paint.load(picture);
      chosen = null;
      setNear(null);
      setLost(picture.lost);
      if (still) {
        finished = true;
        setDone(true);
      }
      requestAnimationFrame(show);
    };

    const point = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      const at = hero.getBoundingClientRect();
      const [x, y] = [event.clientX - at.left, event.clientY - at.top];
      lean = { side: (x / at.width - 0.5) * -0.24, up: (y / at.height - 0.5) * 0.3 };
      pointer = (event.target as Element).closest("a, h1, p, dialog, [data-words]") ? null : { x, y };
      if (still) show();
    };
    const leave = () => {
      lean = { side: 0, up: 0 };
      pointer = null;
      if (still) show();
    };
    const open = (event: MouseEvent) => {
      if (chosen && pointer && !(event.target as Element).closest("a, button, dialog")) story.current?.open(chosen.segment.end);
    };
    const gone = (event: Event) => {
      event.preventDefault();
      setPlain(true);
    };

    const watcher = new ResizeObserver(size);
    watcher.observe(hero);
    const sight = new IntersectionObserver(([entry]) => {
      visible = entry!.isIntersecting;
      if (visible && !frameId && !still) {
        last = 0;
        frameId = requestAnimationFrame(tick);
      }
    });
    sight.observe(hero);
    hero.addEventListener("pointermove", point);
    hero.addEventListener("pointerleave", leave);
    hero.addEventListener("click", open);
    box.addEventListener("focusin", show);
    box.addEventListener("focusout", show);
    sheet.addEventListener("webglcontextlost", gone);
    return () => {
      cancelAnimationFrame(frameId);
      watcher.disconnect();
      sight.disconnect();
      hero.removeEventListener("pointermove", point);
      hero.removeEventListener("pointerleave", leave);
      hero.removeEventListener("click", open);
      box.removeEventListener("focusin", show);
      box.removeEventListener("focusout", show);
      sheet.removeEventListener("webglcontextlost", gone);
    };
  }, [plain, seed]);

  // Without such a graphics card, the same days are drawn flat.
  if (plain) return <Chamber className={styles.frame} copies={COPIES} robot />;

  return (
    <div ref={frame} className={styles.frame}>
      <canvas ref={canvas} className={styles.sky} aria-hidden />
      <div className={styles.front}>
        <div ref={start} className={styles.robot}>
          <Robot size={112} mood={near?.segment.outcome === "lost" ? "worried" : "calm"} />
        </div>
        <button type="button" className={styles.again} disabled={!done} onClick={() => setSeed((old) => old + 101)}>
          <ArrowClockwiseIcon size={18} aria-hidden />
          Run it again
        </button>
      </div>
      <div className={styles.over} data-near={near ? true : undefined}>
        {done &&
          lost.map((line, place) => (
            <button
              key={`${seed} ${line.id}`}
              ref={(element) => void (rings.current[place] = element)}
              type="button"
              className={styles.ring}
              aria-label={`Read the day that lost ${rupees(line.segment.end.lost)}`}
              onClick={() => story.current?.open(line.segment.end)}
              onFocus={(event) => {
                if (event.currentTarget.matches(":focus-visible")) focused.current = line;
              }}
              onBlur={() => (focused.current = null)}
            />
          ))}
        <p ref={tip} className={styles.tip} aria-hidden hidden={!near || focused.current !== null}>
          {near && <span data-lost={near.segment.outcome === "lost" || undefined}>{tell(near)}</span>}
        </p>
      </div>
      <p className="hidden">
        A picture of a forked test. Days start at the robot on the left. The nearer a day comes to losing ₹10,000, the
        further right it is drawn. Most days end well and curl away. {lost.length} days in this picture lost the money,
        and each has a button that tells its story.
      </p>
      <DayDialog ref={story} />
    </div>
  );
}
