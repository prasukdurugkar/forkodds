"use client";

import { ArrowClockwiseIcon } from "@phosphor-icons/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Rules } from "@sim/desk.ts";
import type { Segment } from "@sim/odds.ts";
import { rupees } from "@sim/words.ts";
import { draw, forked, GAP, nearest, wayTo, type Picture, type Track } from "@/lib/tracks";
import styles from "./Chamber.module.css";
import { DayDialog, type DayDialogHandle } from "./DayDialog";
import { Robot } from "./Robot";

/** The robot in the picture: it looks three times before it pays again, and has no fixed key. */
export const CAREFUL: Rules = { onTimeout: "wait", reference: "new", ignores: 0.05, stopAfter: null };

const COPIES = 90;
/** Seconds that a red line needs to run back to the morning. */
const BACK = 1.1;
/** How fast the later refunds travel, in widths of the picture per second. */
const SPEED = 0.2;

interface Paint {
  lines: string[];
  lost: string;
  ink: string;
  paper: string;
}

function paint(element: Element): Paint {
  const read = (name: string) => getComputedStyle(element).getPropertyValue(name).trim();
  return {
    lines: [0, 1, 2, 3, 4].map((stage) => read(`--line-${stage}`)),
    lost: read("--line-lost"),
    ink: read("--mark"),
    paper: read("--mark-inside"),
  };
}

const count = (track: Track) => track.points.length / 2;
const isLost = (track: Track) => track.segment.outcome === "lost";

/** The nearer to losing the money, the thicker the line. */
function thickness({ segment }: Track): number {
  if (segment.outcome === "lost") return 4.4;
  return (segment.outcome === "forked" ? 2.3 : 1.4) + segment.stage * 0.22;
}

export function Chamber({
  segments: given,
  className,
  copies = COPIES,
  robot = false,
}: {
  segments?: Segment[];
  className?: string;
  copies?: number;
  /** Put the robot in front, on the line where all days begin. */
  robot?: boolean;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const base = useRef<HTMLCanvasElement>(null);
  const over = useRef<HTMLCanvasElement>(null);
  const start = useRef<HTMLDivElement>(null);
  const story = useRef<DayDialogHandle>(null);
  const [seed, setSeed] = useState(11);
  const [size, setSize] = useState<{ width: number; height: number; left?: number } | null>(null);
  const [done, setDone] = useState(false);
  const [near, setNear] = useState<{ track: Track; x: number; y: number } | null>(null);
  const chosen = useRef<Track | null>(null);
  const refresh = useRef(() => {});

  const segments = useMemo(() => given ?? forked(CAREFUL, copies, seed), [copies, given, seed]);
  const picture: Picture | null = useMemo(
    () => (size ? draw(segments, size.width / size.height, seed, size.left) : null),
    [segments, size, seed],
  );

  useEffect(() => {
    const watcher = new ResizeObserver(([entry]) => {
      const { width, height } = entry!.contentRect;
      const robotEnds = start.current && start.current.offsetLeft + start.current.offsetWidth;
      const left = robotEnds ? (robotEnds + (width < 700 ? 14 : 26)) / width : undefined;
      if (width && height) {
        setSize((old) => (old?.width === width && old.height === height ? old : { width, height, left }));
      }
    });
    watcher.observe(frame.current!);
    return () => watcher.disconnect();
  }, []);

  const seen = useRef<unknown>(null);

  useEffect(() => {
    if (!picture || !size || !base.current || !over.current) return;
    const { width, height } = size;
    const ratio = Math.min(devicePixelRatio || 1, 2);
    const small = width < 700 ? 0.7 : 1;
    const [context, top] = [base.current, over.current].map((canvas) => {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      const each = canvas.getContext("2d")!;
      each.scale(ratio, ratio);
      each.lineJoin = "round";
      each.lineCap = "round";
      return each;
    }) as [CanvasRenderingContext2D, CanvasRenderingContext2D];
    let colours = paint(base.current);

    const colour = (track: Track) => (isLost(track) ? colours.lost : colours.lines[track.segment.stage]!);

    /** One stretch of a track, from point `first` to point `last`. Days that end get thinner on the way. */
    const line = (on: CanvasRenderingContext2D, track: Track, first: number, last: number, wide: number) => {
      const { points, segment } = track;
      const all = count(track);
      for (let i = Math.max(0, first - 1); i < last - 1; i += 16) {
        const end = Math.min(last - 1, i + 16);
        on.lineWidth = wide * small * (segment.outcome === "ended" ? 1 - 0.55 * (i / all) : 1);
        on.beginPath();
        on.moveTo(points[2 * i]! * width, points[2 * i + 1]! * height);
        for (let j = i + 1; j <= end; j++) on.lineTo(points[2 * j]! * width, points[2 * j + 1]! * height);
        on.stroke();
      }
    };

    const drawn = new Map<Track, number>();
    const advance = (seconds: number) => {
      for (const track of picture.tracks) {
        const all = count(track);
        const before = drawn.get(track) ?? 0;
        if (before >= all || seconds < track.from) continue;
        const part = Math.min(1, (seconds - track.from) / (track.to - track.from));
        const now = Math.round(all * (1 - (1 - part) ** 1.7));
        context.strokeStyle = colour(track);
        line(context, track, before, now, thickness(track));
        drawn.set(track, now);
      }
    };

    /** At the end, every loss is followed back to the start of its day. */
    const ways = picture.lost.map((lost) => wayTo(lost, picture.tracks));
    const traced = new Map<Track, number>();
    const traceBack = (part: number) => {
      context.strokeStyle = colours.lost;
      for (const forward of ways) {
        const way = [...forward].reverse();
        let left = Math.round(way.reduce((sum, track) => sum + count(track), 0) * part);
        for (const track of way) {
          const all = count(track);
          const upTo = Math.min(all, left);
          left -= upTo;
          const key = traced.get(track) ?? 0;
          if (upTo > key) {
            line(context, track, all - upTo, Math.min(all, all - key + 1), 4.4);
            traced.set(track, upTo);
          }
        }
      }
    };

    // Where days were saved and copied.
    const red = new Set(ways.flat());
    const saves = picture.tracks
      .filter(({ segment }) => segment.outcome === "forked")
      .map((track) => ({ track, onRed: red.has(track), x: track.points.at(-2)! * width, y: track.points.at(-1)! * height }))
      .sort((a, b) => Number(a.onRed) - Number(b.onRed));

    // Once all is drawn, a few refunds ride along the lines, again and again.
    const ends = picture.tracks.filter(({ segment }) => segment.outcome === "ended" && segment.stage > 0);
    const riding = [...ends.filter((_, place) => place % Math.ceil(ends.length / 16) === 0), ...picture.lost].map((track) => {
      const way = wayTo(track, picture.tracks);
      const points = way.reduce((sum, each) => sum + count(each), 0);
      return { way, points, lasts: (points * GAP) / SPEED, red: isLost(track) };
    });

    const square = (x: number, y: number, side: number, red: boolean) => {
      top.fillStyle = colours.ink;
      top.beginPath();
      top.roundRect(x - side / 2, y - side / 2, side, side, side * 0.22);
      top.fill();
      const inside = Math.max(0, side - (red ? 5 : 3.4) * small);
      top.fillStyle = colours.paper;
      top.beginPath();
      top.roundRect(x - inside / 2, y - inside / 2, inside, inside, inside * 0.14);
      top.fill();
      if (!red) return;
      top.fillStyle = colours.lost;
      top.beginPath();
      top.arc(x, y, inside * 0.27, 0, 7);
      top.fill();
    };

    /** Everything that lies over the lines. It is drawn anew each time. */
    const cover = (seconds: number) => {
      top.clearRect(0, 0, width, height);
      const picked = chosen.current && wayTo(chosen.current, picture.tracks);
      if (picked) {
        const lost = isLost(chosen.current!);
        for (const track of picked) {
          top.strokeStyle = lost ? colours.lost : colours.ink;
          line(top, track, 0, count(track), 5);
        }
      }
      for (const { track, onRed, x, y } of saves) {
        // It turns red when a loss is followed back to it.
        const red = onRed && traced.has(track);
        if (picked && !picked.includes(track)) continue;
        const age = Math.min(1, (seconds - track.to) / 0.3);
        if (age > 0) square(x, y, (red || picked ? 17 : 8.5) * small * (1 - (1 - age) ** 3), red);
      }
      const later = seconds - picture.seconds - BACK;
      if (picked || later < 0 || later === Infinity) return;
      riding.forEach(({ way, points, lasts, red }, place) => {
        const part = ((later + 9 - ((place * 5) % riding.length) * (9 / riding.length)) % 9) / lasts;
        if (later < ((place * 5) % riding.length) * (9 / riding.length) || part >= 1) return;
        let at = part * (points - 1);
        let track = way[0]!;
        for (track of way) {
          if (at < count(track)) break;
          at -= count(track);
        }
        const i = Math.min(count(track) - 2, Math.floor(at));
        const [x, y] = [track.points[2 * i]! * width, track.points[2 * i + 1]! * height];
        top.save();
        top.translate(x, y);
        top.rotate(Math.atan2(track.points[2 * i + 3]! * height - y, track.points[2 * i + 2]! * width - x));
        const fade = small * Math.min(1, part * 14, (1 - part) * 8);
        top.scale(fade, fade);
        top.fillStyle = red ? colours.lost : colours.ink;
        top.strokeStyle = colours.paper;
        top.lineWidth = 2;
        top.beginPath();
        top.roundRect(-9.5, -6, 19, 12, 3);
        top.fill();
        top.stroke();
        top.restore();
      });
    };

    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let seconds = 0;
    let frameId = 0;
    let visible = true;
    let last = 0;
    let finished = false;

    const whole = () => {
      context.clearRect(0, 0, width, height);
      colours = paint(base.current!);
      drawn.clear();
      traced.clear();
      advance(Infinity);
      traceBack(1);
      finished = true;
      seconds = still ? Infinity : Math.max(seconds, picture.seconds + BACK);
      cover(seconds);
      setDone(true);
    };

    const step = (now: number) => {
      // After a pause in the background, it goes on where it stopped.
      seconds += Math.min(0.05, (now - (last || now)) / 1000);
      last = now;
      if (!finished) {
        advance(seconds);
        const after = seconds - picture.seconds;
        if (after > 0) traceBack(Math.min(1, after / BACK));
        if (after >= BACK) {
          finished = true;
          setDone(true);
        }
      }
      cover(seconds);
      frameId = visible ? requestAnimationFrame(step) : 0;
    };

    // A new size or new colours show the finished picture. Only new days are drawn slowly.
    if (still || seen.current === segments) whole();
    else setDone(false);
    seen.current = segments;

    const sight = new IntersectionObserver(([entry]) => {
      visible = entry!.isIntersecting;
      if (visible && !frameId && !still) {
        last = 0;
        frameId = requestAnimationFrame(step);
      }
    });
    sight.observe(over.current);
    refresh.current = () => still && cover(seconds);
    addEventListener("themechange", whole);
    return () => {
      cancelAnimationFrame(frameId);
      sight.disconnect();
      removeEventListener("themechange", whole);
    };
  }, [picture, segments, size]);

  useEffect(() => {
    chosen.current = near?.track ?? null;
    refresh.current();
  }, [near]);

  const point = useCallback(
    (event: React.PointerEvent) => {
      if (!picture || !size || !done || event.pointerType === "touch") return;
      const box = frame.current!.getBoundingClientRect();
      const x = event.clientX - box.left;
      const y = event.clientY - box.top;
      const track = nearest(picture.tracks, x / size.width, y / size.height, size.width / size.height, 0.035);
      setNear(track && { track, x, y });
    },
    [done, picture, size],
  );

  return (
    <div className={`${styles.chamber} ${className ?? ""}`}>
      <div
        ref={frame}
        className={styles.frame}
        onPointerMove={point}
        onPointerLeave={() => setNear(null)}
        data-near={near ? true : undefined}
        data-many={picture && picture.lost.length > 8 ? true : undefined}
      >
        <canvas ref={base} aria-hidden />
        <canvas ref={over} aria-hidden />
        {robot && (
          <div ref={start} className={styles.robot}>
            <Robot size={112} mood={near && isLost(near.track) ? "worried" : "calm"} />
          </div>
        )}
        {done &&
          picture?.lost.map((track, place) => {
            const { points, segment } = track;
            return (
              <button
                key={segment.id}
                type="button"
                className={styles.loss}
                style={{
                  left: `${points.at(-2)! * 100}%`,
                  top: `${points.at(-1)! * 100}%`,
                  animationDelay: `${place * 70}ms`,
                }}
                aria-label={`Read the day that lost ${rupees(segment.end.lost)}`}
                onClick={() => story.current?.open(segment.end)}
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
            data-lost={near.track.segment.outcome === "lost" || undefined}
            style={{ left: near.x, top: near.y }}
          >
            {tell(near.track)}
          </p>
        )}
      </div>
      <p className="hidden">
        A picture of a forked test. Days start on the left. The nearer a day comes to losing ₹10,000, the further
        right it is drawn. Most days end well and curl away. {picture?.lost.length ?? 0} days in this picture lost the
        money, and each has a button that tells its story.
      </p>
      {!given && (
        <button type="button" className={styles.again} disabled={!done} onClick={() => setSeed((old) => old + 101)}>
          <ArrowClockwiseIcon size={18} aria-hidden />
          Run it again
        </button>
      )}
      <DayDialog ref={story} />
    </div>
  );
}

export function tell({ segment }: { segment: Segment }): string {
  const { end, outcome } = segment;
  const silent =
    end.timeouts === 0 ? "every payment got an answer" : `${end.timeouts} ${end.timeouts === 1 ? "payment" : "payments"} got no answer`;
  if (outcome === "lost") return `Lost ${rupees(end.lost)}. Click the red ring to read this day.`;
  if (outcome === "forked") return `Trouble begins, ${silent} so far. ForkOdds copies the day here.`;
  return end.lost ? `Lost ${rupees(end.lost)}, less than the limit.` : `Ended well: ${silent}.`;
}
