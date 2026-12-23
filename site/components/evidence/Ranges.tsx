import type { CSSProperties } from "react";
import styles from "./Ranges.module.css";

export interface Row {
  name: string;
  /** What was run, in a few words. */
  how: string;
  /** The best estimate. Without one, only the limit in `from` is known. */
  at?: number;
  from: number;
  to?: number;
  /** The values in words. */
  says: string;
  range: string;
  quiet?: boolean;
}

interface Props {
  rows: Row[];
  ticks: [number, string][];
  scale: "log" | "linear";
  caption: string;
  columns: [string, string, string, string];
  /** A line through the picture that everything is compared with. */
  mark?: { at: number; name: string };
}

/** Each row is an estimate with the range around it. A row without an estimate is an arrow: "rarer than". */
export function Ranges({ rows, ticks, scale, caption, columns, mark }: Props) {
  const place = scale === "log" ? Math.log10 : (value: number) => value;
  const first = place(ticks[0]![0]);
  const last = place(ticks.at(-1)![0]);
  const x = (value: number) => `${((place(value) - first) / (last - first)) * 100}%`;

  return (
    <figure className={styles.ranges}>
      <div className={styles.chart} aria-hidden>
        <div className={styles.axis}>
          {ticks.map(([value, name]) => (
            <span key={value} style={{ left: x(value) }}>
              {name}
            </span>
          ))}
        </div>
        <div className={styles.grid}>
          {ticks.map(([value]) => (
            <i key={value} style={{ left: x(value) }} />
          ))}
          {mark && <i className={styles.mark} style={{ left: x(mark.at) }} />}
        </div>
        {rows.map((row) => (
          <div key={row.name} className={styles.row} data-quiet={row.quiet || undefined}>
            <p>
              <b>{row.name}</b>
              <span>{row.how}</span>
            </p>
            <div
              className={styles.track}
              style={{ "--from": x(row.from), "--to": row.to === undefined ? "100%" : x(row.to) } as CSSProperties}
            >
              <i className={styles.range} data-open={row.to === undefined || undefined} />
              {row.at !== undefined && <i className={styles.at} style={{ left: x(row.at) }} />}
              <span className={styles.value} style={{ left: x(row.at ?? row.from) }} data-side={side(x(row.at ?? row.from))}>
                {row.says}
              </span>
              <span className={styles.tip} data-side={side(x(row.from))}>{row.range}</span>
            </div>
          </div>
        ))}
      </div>
      <figcaption>{caption}</figcaption>
      <details>
        <summary>See it as a table</summary>
        <div className={styles.scroll}>
          <table>
            <thead>
              <tr>
                {columns.map((name) => (
                  <th key={name} scope="col">
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.name}>
                  <th scope="row">{row.name}</th>
                  <td>{row.how}</td>
                  <td>{row.says}</td>
                  <td>{row.range}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

const side = (x: string) => (parseFloat(x) > 60 ? "left" : "right");
