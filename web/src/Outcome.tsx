import { Command } from "./Command.tsx";
import type { Advice, Outcome as Kind, RealTest, Recheck } from "./realTest.ts";

const KEYS: Record<Kind, string> = {
  fine: "nothing went wrong",
  problem: "another problem",
  loss: "some harm",
  disaster: "disaster",
};

export function Outcome({ test }: { test: RealTest }) {
  const { outcomes, result, problem } = test;
  const count = (kind: Kind) => outcomes.filter((each) => each === kind).length;
  return (
    <div className="result">
      <div className="verdict" aria-live="polite">
        <h2 key={result?.headline ?? test.step}>{result?.headline ?? (problem ? "No answer yet" : doing(test))}</h2>
        {!result && !problem && (test.step === "forking" || test.step === "again") && (
          <progress value={test.done} max={test.total} aria-label={doing(test)} />
        )}
        {problem && <p className="judgement unsafe">{problem}</p>}
      </div>

      {outcomes.length > 0 && (
        <figure className="runs">
          <div className="squares" aria-hidden="true">
            {outcomes.map((kind, index) => (
              <i key={index} className={kind} />
            ))}
          </div>
          <figcaption>
            <span>One square is one run.</span>
            {(Object.keys(KEYS) as Kind[]).map(
              (kind) =>
                count(kind) > 0 && (
                  <span key={kind} className={`key ${kind}`}>
                    {count(kind)} {KEYS[kind]}
                  </span>
                ),
            )}
          </figcaption>
        </figure>
      )}

      {result && (
        <>
          <p className="meaning">{result.summary}</p>
          {result.before && (
            <p className="meaning">
              <strong>The test before this one:</strong> {result.before}
            </p>
          )}
          {!!result.rechecks?.length && <Rechecks rechecks={result.rechecks} />}
          {result.advice && <Fix advice={result.advice} />}
          {result.remarks.map((remark) => (
            <p key={remark} className="note">
              {remark}
            </p>
          ))}
          {result.cost && <p className="note">This test cost {result.cost}.</p>}
          <a className="button" href={result.report} target="_blank" rel="noreferrer">
            Read the full report
          </a>
        </>
      )}
    </div>
  );
}

function doing({ step, done, total }: RealTest): string {
  if (step === "again") return "Playing your last mistakes again";
  if (step === "ordinary") return done ? `Run ${done} of ${total}` : "Starting";
  return step === "looking" ? "Finding the risky moments" : "Playing different futures";
}

const AGAIN = { happens: "Still happens", gone: "Gone", unclear: "Unclear" };

/** The same bad luck as last time, so that a change shows what it did. */
function Rechecks({ rechecks }: { rechecks: Recheck[] }) {
  return (
    <div>
      <h3>The mistakes of the last test, with the same bad luck</h3>
      <ul className="rechecks">
        {rechecks.map(({ name, verdict, disasters, runs }) => (
          <li key={name} className={verdict}>
            <strong>{AGAIN[verdict]}.</strong> {name}: {disasters} of {runs} runs.
          </li>
        ))}
      </ul>
    </div>
  );
}

function Fix({ advice }: { advice: Advice }) {
  return (
    <section className="advice">
      <h2>How to fix this</h2>
      <h3>{advice.title}</h3>
      <p>{advice.why}</p>
      <ol>
        {advice.steps.map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
      {advice.code && (
        <>
          <p className="note">In {advice.code_for}:</p>
          <Command>{advice.code}</Command>
        </>
      )}
      <p>Change your code, then test again to see whether it helped.</p>
    </section>
  );
}
