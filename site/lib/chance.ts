/** The arithmetic behind "a hundred clean tests prove little". */

/** The chance that `runs` runs all go well, when 1 in `odds` ends in the disaster. */
export function allClean(odds: number, runs: number): number {
  return (1 - 1 / odds) ** runs;
}

/** How many clean runs show that a disaster is rarer than 1 in `odds`, as in docs/CI.md. */
export function runsToProve(odds: number): number {
  return Math.ceil(Math.log(0.025) / Math.log(1 - 1 / odds));
}

/** "98 in 100", but never "100 in 100" for something that can still happen. */
export function inHundred(part: number): string {
  const whole = Math.round(part * 100);
  if (whole === 100 && part < 1) return "more than 99 in 100";
  if (whole === 0 && part > 0) return "fewer than 1 in 100";
  return `${whole} in 100`;
}

/** Odds that are easy to say: 6,397 becomes 6,400. */
export function rounded(odds: number): string {
  return Number(odds.toPrecision(2)).toLocaleString("en");
}
