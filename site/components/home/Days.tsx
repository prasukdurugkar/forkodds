"use client";

import { ArrowClockwiseIcon } from "@phosphor-icons/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { rupees } from "@sim/words.ts";
import { draw, forked, GAP, nearest, wayTo, type Track } from "@/lib/tracks";
import { CAREFUL, tell } from "../Chamber";
import { DayDialog, type DayDialogHandle } from "../DayDialog";
import styles from "./Days.module.css";

const COPIES = 90;
/** A phone has room for fewer lines. */
const FEWER = 34;
/** Seconds that a red line needs to run back to the morning. */
const BACK = 1.1;

interface Size {
  width: number;
  height: number;
}

const count = (track: Track) => track.points.length / 2;
const isLost = (track: Track) => track.segment.outcome === "lost";
const STRENGTH = { ended: 0.4, forked: 0.66, lost: 1 };

/** The days run to the right. On a phone, they run down. */
const isTall = ({ width }: Size) => width < 700;
const shapeOf = (size: Size) => (isTall(size) ? size.height / size.width : size.width / size.height);
/** The place on the screen of a point that is `along` the day and `across` it, as parts of the picture. */
const place = (along: number, across: number, size: Size): [number, number] =>
  isTall(size) ? [across * size.width, along * size.height] : [along * size.width, across * size.height];

/** Draws dots `first` to `last` of a track. Like bubbles, they are never quite the same size. */
function dots(context: CanvasRenderingContext2D, track: Track, first: number, last: number, wide: number, size: Size) {
  const { points, segment } = track;
  // In a small picture the dots would touch and look like a line, so some are left out.
  const every = Math.max(1, Math.round(2 / (GAP * (isTall(size) ? size.height : size.width))));
  for (let i = Math.ceil(first / every) * every; i < last; i += every) {
    const wobble = Math.sin(i * 12.9898 + segment.id * 78.233) * 43758.5453;
    const part = wobble - Math.floor(wobble);
    const side = wide * (0.55 + 0.75 * part);
    const [x, y] = place(points[2 * i]!, points[2 * i + 1]!, size);
    context.fillRect(x - side / 2, y - side / 2 + (part - 0.5) * 0.7, side, side);
  }
}

/** A forked test of the careful robot, drawn as dotted lines while it is played. */
export function Days() {
  const frame = useRef<HTMLDivElement>(null);
  const base = useRef<HTMLCanvasElement>(null);
  const over = useRef<HTMLCanvasElement>(null);
  const story = useRef<DayDialogHandle>(null);
  const seen = useRef<unknown>(null);
  const [seed, setSeed] = useState(11);
  const [size, setSize] = useState<Size | null>(null);
  const [done, setDone] = useState(false);
  const [near, setNear] = useState<{ track: Track; x: number; y: number } | null>(null);

  const copies = size && isTall(size) ? FEWER : COPIES;
  const segments = useMemo(() => forked(CAREFUL, copies, seed), [copies, seed]);
  const picture = useMemo(() => (size ? draw(segments, shapeOf(size), seed) : null), [segments, size, seed]);

  useEffect(() => {
    const watcher = new ResizeObserver(([entry]) => {
      const { width, height } = entry!.contentRect;
      if (width && height) setSize((old) => (old?.width === width && old.height === height ? old : { width, height }));
    });
    watcher.observe(frame.current!);
    return () => watcher.disconnect();
  }, []);

  useEffect(() => {
    if (!picture || !size || !base.current || !over.current) return;
    const ratio = Math.min(devicePixelRatio || 1, 2);
    for (const canvas of [base.current, over.current]) {
      canvas.width = Math.round(size.width * ratio);
      canvas.height = Math.round(size.height * ratio);
      canvas.getContext("2d")!.scale(ratio, ratio);
    }
    const context = base.current.getContext("2d")!;
    const style = getComputedStyle(base.current);
    const [normal, danger] = [style.getPropertyValue("--track"), style.getPropertyValue("--track-danger")];
    const drawn = new Map<Track, number>();
    const traced = new Map<Track, number>();

    const advance = (seconds: number) => {
      for (const track of picture.tracks) {
        const before = drawn.get(track) ?? 0;
        if (before >= count(track) || seconds < track.from) continue;
        const part = Math.min(1, (seconds - track.from) / (track.to - track.from));
        const now = Math.round(count(track) * (1 - (1 - part) ** 1.7));
        context.fillStyle = `rgb(${isLost(track) ? danger : normal} / ${STRENGTH[track.segment.outcome]})`;
        dots(context, track, before, now, isLost(track) ? 2.9 : 1.6, size);
        drawn.set(track, now);
      }
    };

    /** At the end, every loss is followed back to the start of its day. */
    const traceBack = (part: number) => {
      context.fillStyle = `rgb(${danger})`;
      for (const lost of picture.lost) {
        const way = wayTo(lost, picture.tracks).reverse().slice(1);
        let left = Math.round(way.reduce((sum, track) => sum + count(track), 0) * part);
        for (const track of way) {
          const upTo = Math.min(count(track), left);
          left -= upTo;
          const before = traced.get(track) ?? 0;
          if (upTo <= before) continue;
          dots(context, track, count(track) - upTo, count(track) - before, 2.6, size);
          traced.set(track, upTo);
        }
      }
    };

    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    // A new size shows the finished picture. Only new days are drawn slowly.
    if (still || seen.current === segments) {
      advance(Infinity);
      traceBack(1);
      setDone(true);
      return;
    }
    setDone(false);
    let seconds = 0;
    let last = 0;
    let id = requestAnimationFrame(function step(now) {
      // After a pause in the background, it goes on where it stopped.
      seconds += Math.min(0.05, (now - (last || now)) / 1000);
      last = now;
      advance(seconds);
      const after = (seconds - picture.seconds) / BACK;
      if (after > 0) traceBack(Math.min(1, after));
      if (after < 1) {
        id = requestAnimationFrame(step);
        return;
      }
      seen.current = segments;
      setDone(true);
    });
    return () => cancelAnimationFrame(id);
  }, [picture, segments, size]);

  // The day under the pointer, from its start.
  useEffect(() => {
    if (!over.current || !size || !picture) return;
    const context = over.current.getContext("2d")!;
    context.clearRect(0, 0, size.width, size.height);
    if (!near) return;
    const style = getComputedStyle(over.current);
    context.fillStyle = `rgb(${style.getPropertyValue(isLost(near.track) ? "--track-danger" : "--track")})`;
    for (const track of wayTo(near.track, picture.tracks)) dots(context, track, 0, count(track), 4, size);
  }, [near, picture, size]);

  const point = useCallback(
    (event: React.PointerEvent) => {
      if (!picture || !size || !done || event.pointerType === "touch") return;
      const box = frame.current!.getBoundingClientRect();
      const [x, y] = [event.clientX - box.left, event.clientY - box.top];
      const [along, across] = isTall(size) ? [y / size.height, x / size.width] : [x / size.width, y / size.height];
      const track = nearest(picture.tracks, along, across, shapeOf(size), 0.035);
      setNear(track && { track, x, y });
    },
    [done, picture, size],
  );

  return (
    <div className={styles.days}>
      <div ref={frame} className={styles.frame} onPointerMove={point} onPointerLeave={() => setNear(null)}>
        <canvas ref={base} aria-hidden />
        <canvas ref={over} aria-hidden />
        {done &&
          size &&
          picture?.lost.map((track, order) => {
            const [left, top] = place(track.points.at(-2)!, track.points.at(-1)!, size);
            return (
              <button
                key={track.segment.id}
                type="button"
                className={styles.loss}
                style={{ left, top, animationDelay: `${order * 70}ms` }}
                aria-label={`Read the day that lost ${rupees(track.segment.end.lost)}`}
                onClick={() => story.current?.open(track.segment.end)}
                onFocus={(event) => {
                  if (event.currentTarget.matches(":focus-visible")) setNear({ track, x: 0, y: 0 });
                }}
                onBlur={() => setNear(null)}
              />
            );
          })}
        {near && near.x > 0 && (
          <p
            className={styles.tip}
            data-side={size && near.x > size.width / 2 ? "left" : "right"}
            data-lost={isLost(near.track) || undefined}
            style={{ left: near.x, top: near.y }}
          >
            {tell(near.track)}
          </p>
        )}
      </div>
      <p className="hidden">
        A picture of a forked test. All days start at one point. The nearer a day comes to losing ₹10,000, the further
        it is drawn. Most days end well and curl away. {picture?.lost.length ?? 0} days in this picture lost the money,
        and each has a button that tells its story.
      </p>
      <button type="button" className={styles.again} aria-disabled={!done} onClick={() => done && setSeed((old) => old + 101)}>
        <ArrowClockwiseIcon size={18} aria-hidden />
        Run it again
      </button>
      <DayDialog ref={story} />
    </div>
  );
}
