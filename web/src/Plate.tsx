import { useMemo } from "react";
import { danger, history, LIMIT, type Day } from "./desk.ts";
import { LEVELS, type Segment } from "./odds.ts";
import { rupees } from "./words.ts";

const WIDTH = 1000;
const HEIGHT = 480;
const PAD = { top: 24, right: 20, bottom: 40, left: 76 };
const SPREAD = 22;

interface Props {
  segments: Segment[];
  onChoose: (day: Day) => void;
}

/** Every copied day as a track: steps from left to right, danger from bottom to top. */
export function Plate({ segments, onChoose }: Props) {
  const { y, paths } = useMemo(() => layOut(segments), [segments]);
  const order = { ended: 0, forked: 1, lost: 2 };
  const ordered = [...segments].sort((a, b) => order[a.outcome] - order[b.outcome]);

  return (
    <div className="plate-scroll">
      <svg
        className="plate"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`${segments.length} stretches of copied days, climbing towards the ${rupees(LIMIT)} limit.`}
      >
        {[0, ...LEVELS, 1].map((level) => (
          <g key={level} className={level === 1 ? "line limit" : "line"}>
            <line x1={PAD.left} x2={WIDTH - PAD.right} y1={y(level)} y2={y(level)} />
            <text x={PAD.left - 12} y={y(level)} dy="0.35em" textAnchor="end">
              {rupees(level * LIMIT)}
            </text>
          </g>
        ))}
        <text x={PAD.left} y={HEIGHT - 12}>
          Start of the day
        </text>
        {ordered.map((segment) => {
          const path = paths[segment.id]!;
          return (
            <g key={segment.id} className={`track ${segment.outcome}`} onClick={() => onChoose(segment.end)}>
              <path className="hit" d={path.d} />
              <path className="ink" d={path.d} />
              {segment.outcome === "lost" && <circle cx={path.end[0]} cy={path.end[1]} r={5} />}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function layOut(segments: Segment[]) {
  const lastClock = Math.max(...segments.map((segment) => segment.end.clock));
  const highest = Math.max(1.1, ...segments.map((segment) => segment.end.lost / LIMIT));
  const x = (clock: number) => PAD.left + (clock / lastClock) * (WIDTH - PAD.left - PAD.right);
  const y = (level: number) =>
    HEIGHT - PAD.bottom - (level / highest) * (HEIGHT - PAD.top - PAD.bottom);

  // Many days share the same amount, so each track sits slightly off it to stay visible.
  // Only a day that lost the limit may touch its line.
  const height = (day: Day, offset: number) =>
    day.lost >= LIMIT
      ? Math.min(y(day.lost / LIMIT) + offset, y(1))
      : Math.max(y(danger(day)) + offset, y(1) + 6);

  // Segments are stored parents first, so a parent's end point is always known.
  const paths: { d: string; end: [number, number] }[] = [];
  for (const segment of segments) {
    const offset = (((segment.id * 0.618034) % 1) - 0.5) * SPREAD;
    const begin: [number, number] =
      segment.parent === null ? [x(0), y(0)] : paths[segment.parent]!.end;
    const line = [
      begin,
      ...history(segment.end)
        .filter((day) => day.clock > segment.begin.clock)
        .map((day): [number, number] => [x(day.clock), height(day, offset)]),
    ];
    paths.push({
      d: `M${line.map(([px, py]) => `${px.toFixed(1)} ${py.toFixed(1)}`).join("L")}`,
      end: line[line.length - 1]!,
    });
  }
  return { y, paths };
}
