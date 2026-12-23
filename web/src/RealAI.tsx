import { useState } from "react";
import { CODE, INSTALL } from "./code.ts";
import { Command } from "./Command.tsx";
import { useRealTest, type Outcome, type RealTest, type Status, type World } from "./realTest.ts";

const SIZES: Record<string, string> = { quick: "Quick", normal: "Normal", deep: "Deep" };

const KEYS: Record<Outcome, string> = {
  fine: "nothing went wrong",
  problem: "another problem",
  loss: "some harm",
  disaster: "disaster",
};

export function RealAI() {
  const { status, test, running, start, stop } = useRealTest();
  return (
    <section className="real" id="real-ai">
      <h2>Now test a real AI</h2>
      {status === "missing" ? (
        <Setup />
      ) : (
        status && (
          <div className="bench">
            <RealForm status={status} running={running} onStart={start} onStop={stop} />
            {test ? (
              <Outcome test={test} />
            ) : (
              <p className="empty">
                {status.ai} does the job again and again with pretend tools. Nothing real is touched.
              </p>
            )}
          </div>
        )
      )}
    </section>
  );
}

/** Shown on a public copy of the page, which has no key and no server. */
function Setup() {
  return (
    <div className="setup">
      <p>
        This needs ForkOdds running on your own computer, so that your API key never leaves it. With
        it running, you write instructions here in plain English and watch a real AI follow them, or
        not.
      </p>
      <div>
        <p className="note">
          You need Python 3.11 or newer. The <a href={CODE}>guide on GitHub</a> shows how to set up
          your key.
        </p>
        <Command>{INSTALL}</Command>
        <Command>forkodds serve</Command>
        <p className="note">No key? This one is free and uses a pretend AI:</p>
        <Command>forkodds serve --ai pretend</Command>
      </div>
    </div>
  );
}

interface FormProps {
  status: Status;
  running: boolean;
  onStart: (world: World, instructions: string, size: string) => void;
  onStop: () => void;
}

function RealForm({ status, running, onStart, onStop }: FormProps) {
  const [world, setWorld] = useState(status.worlds[0]!);
  const [instructions, setInstructions] = useState(world.instructions);
  const [size, setSize] = useState("quick");
  const { budget } = status;
  const change = (next: World) => {
    // Keep what the visitor wrote, but not another job's ready-made text.
    if (instructions === world.instructions) setInstructions(next.instructions);
    setWorld(next);
  };

  return (
    <form
      className="rules"
      onSubmit={(event) => {
        event.preventDefault();
        onStart(world, instructions, size);
      }}
    >
      <fieldset>
        <legend>Its job</legend>
        <div className="options">
          {status.worlds.map((each) => (
            <label key={each.id}>
              <input type="radio" name="world" checked={each.id === world.id} onChange={() => change(each)} />
              {each.title}
            </label>
          ))}
        </div>
        <p className="help">The disaster: {world.disaster}.</p>
      </fieldset>

      {status.reads_instructions ? (
        <div>
          <label className="field" htmlFor="instructions">
            Your instructions
          </label>
          <textarea
            id="instructions"
            rows={9}
            maxLength={4000}
            required
            value={instructions}
            onChange={(event) => setInstructions(event.target.value)}
          />
          {instructions !== world.instructions && (
            <button type="button" className="small" onClick={() => setInstructions(world.instructions)}>
              Use the original text
            </button>
          )}
        </div>
      ) : (
        <p className="help">This AI is free and follows fixed rules. A real one reads instructions that you write here.</p>
      )}

      <fieldset className="inline">
        <legend>How thorough</legend>
        <div className="options">
          {Object.entries(status.sizes).map(([name, runs]) => (
            <label key={name}>
              <input type="radio" name="size" checked={name === size} onChange={() => setSize(name)} />
              {SIZES[name] ?? name} ({runs} runs)
            </label>
          ))}
        </div>
        <p className="help">Each test also plays forked runs. More runs give a surer answer.</p>
      </fieldset>

      {running ? (
        <button type="button" className="primary" onClick={onStop}>
          Stop the test
        </button>
      ) : (
        <button type="submit" className="primary">
          Test {status.ai}
        </button>
      )}
      {budget && (
        <p className="help">
          {budget.spent} of your {budget.limit} limit spent.
        </p>
      )}
    </form>
  );
}

function Outcome({ test }: { test: RealTest }) {
  const { outcomes, result, problem } = test;
  const count = (kind: Outcome) => outcomes.filter((each) => each === kind).length;
  return (
    <div className="result">
      <div className="verdict" aria-live="polite">
        <h2 key={result?.headline ?? test.step}>{result?.headline ?? (problem ? "No answer yet" : doing(test))}</h2>
        {!result && !problem && test.step === "forking" && (
          <progress value={test.done} max={test.total} aria-label="Forked runs" />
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
            {(Object.keys(KEYS) as Outcome[]).map(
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
          {result.remarks.map((remark) => (
            <p key={remark} className="note">
              {remark}
            </p>
          ))}
          <a className="button" href={result.report} target="_blank" rel="noreferrer">
            Read the full report
          </a>
        </>
      )}
    </div>
  );
}

function doing({ step, done, total }: RealTest): string {
  if (step === "ordinary") return done ? `Run ${done} of ${total}` : "Starting";
  return step === "looking" ? "Finding the risky moments" : "Playing different futures";
}
