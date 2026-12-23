import { useLayoutEffect, useRef, useState } from "react";
import { link, share, short, VERDICTS, when, type Result } from "./api.ts";

const HEIGHT = 300;
const LEFT = 104;
const EDGE = 16;

/** Where a result sits between the rarest and the most common odds on show, from 0 to 1. */
function scale(results: Result[]) {
  const lows = results.map(({ odds, range }) => range.low || Math.min(odds || 1, range.high) / 3);
  const bottom = Math.floor(Math.log10(Math.min(...lows)));
  const top = Math.min(0, Math.ceil(Math.log10(Math.max(...results.map(({ range }) => range.high)))));
  const span = Math.max(1, top - bottom);
  return {
    decades: Array.from({ length: span + 1 }, (_, i) => bottom + i),
    place: (odds: number) => (odds > 0 ? Math.max(0, (Math.log10(odds) - bottom) / span) : 0),
  };
}

/** A small picture for the list of projects. */
export function Strip({ results }: { results: Result[] }) {
  const { place } = scale(results);
  return (
    <svg className="strip" viewBox="0 0 300 48" preserveAspectRatio="xMinYMid meet" aria-hidden="true">
      {results.map((result, i) => {
        const x = 5 + i * 10;
        const y = (odds: number) => 44 - 40 * place(odds);
        return (
          <g key={result.id} className={result.verdict ?? ""}>
            <line x1={x} x2={x} y1={y(result.range.low)} y2={y(result.range.high)} />
            {result.odds > 0 && <circle cx={x} cy={y(result.odds)} r={3} />}
          </g>
        );
      })}
    </svg>
  );
}

/** Every test in order, with its range. Higher means more often. */
export function History({ results }: { results: Result[] }) {
  const box = useRef<HTMLElement>(null);
  const [width, setWidth] = useState(0);
  const [chosen, setChosen] = useState<Result | null>(null);
  useLayoutEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);

  const { decades, place } = scale(results);
  const y = (odds: number) => HEIGHT - EDGE - (HEIGHT - 2 * EDGE) * place(odds);
  const step = Math.min(56, (width - LEFT - EDGE) / results.length);
  const x = (i: number) => LEFT + step * (i + 0.5);
  const shown = chosen && results.includes(chosen) ? chosen : results.at(-1)!;
  const every = Math.ceil(decades.length / 6);
  return (
    <figure className="history" ref={box} onPointerLeave={() => setChosen(null)}>
      <figcaption>
        How often the disaster happens in each test, oldest first. The bar is the likely range. Lower is better.
      </figcaption>
      {width > 0 && (
        <svg width={width} height={HEIGHT}>
          {decades.filter((_, i) => i % every === 0).map((power) => (
            <g key={power} className="line">
              <line x1={LEFT} x2={width} y1={y(10 ** power)} y2={y(10 ** power)} />
              <text x={0} y={y(10 ** power)} dy="0.35em">{power === 0 ? "Every run" : share(10 ** power)}</text>
            </g>
          ))}
          {results.map((result, i) => (
            <a
              key={result.id}
              href={link("results", result.id)}
              className={`test ${result.verdict ?? ""} ${result === shown ? "chosen" : ""}`}
              aria-label={`${when(result.received)}, ${result.headline}`}
              onPointerEnter={() => setChosen(result)}
              onFocus={() => setChosen(result)}
              onBlur={() => setChosen(null)}
            >
              <rect x={x(i) - step / 2} y={0} width={step} height={HEIGHT} />
              <line x1={x(i)} x2={x(i)} y1={y(result.range.low)} y2={y(result.range.high)} />
              {result.odds > 0 && <circle cx={x(i)} cy={y(result.odds)} r={Math.min(5, step / 2)} />}
            </a>
          ))}
        </svg>
      )}
      <p className="chosen-test">
        <strong>{short(shown)}</strong>
        <span>
          {shown.range.low > 0
            ? `likely between ${share(shown.range.low)} and ${share(shown.range.high)}`
            : "no disaster was seen"}
        </span>
        <span>{shown.verdict ? VERDICTS[shown.verdict] : "No limit set"}</span>
        <span>{when(shown.received)}</span>
        <span>{[shown.branch, shown.version.slice(0, 8)].filter(Boolean).join(", ")}</span>
      </p>
      {results.some(({ verdict }) => verdict === "fail") && (
        <p className="legend"><span className="failed">Failed</span><span>Any other result</span></p>
      )}
    </figure>
  );
}
