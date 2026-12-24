import { useEffect, useState } from "react";
import { INSTALL } from "./code.ts";
import { Command } from "./Command.tsx";
import { takeSecret, useMyAgent, type Company, type Found, type Place } from "./myAgent.ts";
import { Outcome } from "./Outcome.tsx";
import { useRealTest } from "./realTest.ts";

const SECRET = takeSecret();
const COMPANIES = { stripe: "Stripe", razorpay: "Razorpay" };
const SIZES = {
  quick: "Quick: 20 days, 5 to 10 minutes",
  normal: "Normal: 50 days, up to half an hour",
  deep: "Deep: 100 days, an hour or more",
};
type Size = keyof typeof SIZES;

export function MyAgent() {
  const { found, state, error, busy, look, example } = useMyAgent(SECRET);
  return (
    <section className="mine" id="my-agent">
      <h2>Test your own agent</h2>
      <p className="lead">
        An agent is a program in which an AI can press buttons, such as “send refund”. ForkOdds
        starts yours again and again with a pretend Stripe or Razorpay, makes things go wrong, and
        tells you how often a customer gets paid twice, and how to fix it.
      </p>
      <p className="meaning">
        For a first look at your code, run <code>forkodds scan</code> in its folder. It takes seconds,
        starts nothing, and points at the lines that can pay twice.
      </p>
      {state === "missing" && <OnYourComputer />}
      {state === "locked" && (
        <p className="meaning">
          <strong>Open the address from your terminal.</strong> It ends with a secret that lets this
          page start your agent. ForkOdds prints it when you run <code>forkodds serve</code>.
        </p>
      )}
      {state === "ready" && <Bench found={found} error={error} busy={busy} look={look} example={example} />}
    </section>
  );
}

/** On a public copy of the page, which can't reach anybody's agent. */
function OnYourComputer() {
  return (
    <div className="setup">
      <p>
        Your agent is on your computer, so this part works there too. Run these two commands in your
        agent's folder, and open the address it prints. You don't have an agent? ForkOdds makes a
        small one for you to try.
      </p>
      <div>
        <Command>{INSTALL}</Command>
        <Command>forkodds serve</Command>
      </div>
    </div>
  );
}

interface BenchProps {
  found: Found | null;
  error: string;
  busy: boolean;
  look: (place: Partial<Place>) => void;
  example: (company: Company) => void;
}

function Bench({ found, error, busy, look, example }: BenchProps) {
  const { status, test, running, start, stop } = useRealTest();
  const [folder, setFolder] = useState("");
  const [command, setCommand] = useState("");
  const [size, setSize] = useState<Size>("quick");
  const [hard, setHard] = useState(true);
  useEffect(() => {
    if (!found) return;
    setFolder(found.folder);
    setCommand(found.start);
  }, [found]);
  if (!found) return error ? <p className="judgement unsafe">{error}</p> : null;

  const changed = folder !== found.folder || command !== found.start;
  const place = { folder, start: command, company: found.company };
  const budget = status && status !== "missing" ? status.budget : null;

  return (
    <div className="bench">
      <form
        className="rules"
        onSubmit={(event) => {
          event.preventDefault();
          if (changed || !found.ready) look(place);
          else start("/api/agent/test", { ...place, size, hard: hard && !!found.company }, SECRET);
        }}
      >
        <fieldset disabled={running}>
          <legend>Your agent</legend>
          {found.agents.length > 0 && (
            <div className="options">
              {found.agents.map((agent) => (
                <label key={agent.folder + agent.start}>
                  <input
                    type="radio"
                    name="agent"
                    checked={agent.folder === folder && agent.start === command}
                    onChange={() => look({ folder: agent.folder, start: agent.start })}
                  />
                  {agent.title}
                </label>
              ))}
            </div>
          )}
          <label className="stacked">
            Its folder
            <input type="text" value={folder} spellCheck={false} onChange={(e) => setFolder(e.target.value)} />
          </label>
          {(command || !found.has_settings || folder !== found.folder) && <label className="stacked">
            The command that starts it
            <input
              type="text"
              value={command}
              placeholder="python agent.py"
              spellCheck={false}
              disabled={found.has_settings && folder === found.folder}
              onChange={(e) => setCommand(e.target.value)}
            />
          </label>}
          {found.has_settings && (
            <p className="help">Using the settings in forkodds.toml, in that folder. You can edit that file.</p>
          )}
        </fieldset>

        {!found.has_settings && command && (
          <fieldset className="inline" disabled={running}>
            <legend>It sends refunds through</legend>
            <div className="options">
              {Object.entries(COMPANIES).map(([id, name]) => (
                <label key={id}>
                  <input
                    type="radio"
                    name="company"
                    checked={found.company === id}
                    onChange={() => look({ ...place, company: id as Company })}
                  />
                  {name}
                </label>
              ))}
            </div>
          </fieldset>
        )}

        {(found.company || !found.has_settings) && <fieldset disabled={running}>
          <legend>How bad are the days?</legend>
          <div className="options">
            <label>
              <input type="radio" name="hard" checked={hard} onChange={() => setHard(true)} />
              Very bad: 1 in 4 refunds is answered too late
            </label>
            <label>
              <input type="radio" name="hard" checked={!hard} onChange={() => setHard(false)} />
              As in the settings, usually 1 in 100
            </label>
          </div>
          <p className="help">Start with very bad days. They show a mistake sooner.</p>
        </fieldset>}

        <fieldset disabled={running}>
          <legend>How thorough</legend>
          <div className="options">
            {Object.entries(SIZES).map(([id, name]) => (
              <label key={id}>
                <input type="radio" name="agent-size" checked={size === id} onChange={() => setSize(id as Size)} />
                {name}
              </label>
            ))}
          </div>
        </fieldset>

        {running ? (
          <button type="button" className="primary" onClick={stop}>
            Stop the test
          </button>
        ) : (
          <button type="submit" className="primary">
            {changed || !found.ready ? "Check my agent" : test?.result ? "Test it again" : "Test my agent"}
          </button>
        )}
        <p className="help">
          It uses your own AI key, and stops at {budget?.limit ?? "$1.00"}. The payment side is pretend, so
          no money moves.
        </p>
      </form>

      <div className="outcome-column">
        {error && <p className="judgement unsafe">{error}</p>}
        {!running && <Missing found={found} busy={busy} onExample={example} />}
        {test ? (
          <Outcome test={test} />
        ) : (
          found.ready && (
            <p className="empty">Your agent is ready. Press “Test my agent”, and the days show up here.</p>
          )
        )}
      </div>
    </div>
  );
}

function Missing(props: { found: Found; busy: boolean; onExample: (company: Company) => void }) {
  const { found, busy, onExample } = props;
  if (!found.start && !found.has_settings) {
    return (
      <div className="missing">
        <h3>{found.agents.length ? "Choose one of your agents" : "I found no agent in this folder"}</h3>
        <p>
          {found.agents.length
            ? "More than one program here uses an AI and a payment company."
            : "Write its folder and command on the left. Or start with a small example that works, and that makes a real mistake you can fix."}
        </p>
        <div className="ways">
          <button type="button" disabled={busy} onClick={() => onExample("razorpay")}>Make a Razorpay example</button>
          <button type="button" disabled={busy} onClick={() => onExample("stripe")}>Make a Stripe example</button>
        </div>
      </div>
    );
  }
  if (!found.problems.length) return null;
  return (
    <div className="missing">
      <h3>{found.ready ? "Good to know" : "Before the first test"}</h3>
      <ol>
        {found.problems.map(({ title, text, code }) => (
          <li key={title}>
            <strong>{title}</strong>
            <p>{text}</p>
            {code && <Command>{code}</Command>}
          </li>
        ))}
      </ol>
      {!found.ready && <p className="note">Then press “Check my agent”.</p>}
    </div>
  );
}
