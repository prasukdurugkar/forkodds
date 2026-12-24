import { useState } from "react";
import { CODE, INSTALL, PACKAGE } from "./code.ts";
import { Command } from "./Command.tsx";
import { DayStory } from "./DayStory.tsx";
import type { Day, Rules } from "./desk.ts";
import { Findings } from "./Findings.tsx";
import { Assistant } from "./Assistant.tsx";
import { MyAgent } from "./MyAgent.tsx";
import { Plate } from "./Plate.tsx";
import { RealAI } from "./RealAI.tsx";
import { Result } from "./Result.tsx";
import { RulesForm } from "./RulesForm.tsx";
import { useTester, type Test } from "./useTester.ts";
import { about, describeRules } from "./words.ts";
import { YourProduct } from "./YourProduct.tsx";

const FIRST_ROBOT: Rules = { onTimeout: "retry", reference: "new", ignores: 0.05, stopAfter: null };

export function App() {
  const { tests, test, rewind, rewound, error } = useTester();
  const [rules, setRules] = useState(FIRST_ROBOT);
  const [chosen, setChosen] = useState<Day | null>(null);
  const latest = tests.at(-1);

  const choose = (day: Day) => {
    if (!latest) return;
    setChosen(day);
    rewind(day, latest.rules);
  };

  return (
    <main className="page">
      <header className="intro">
        <nav>
          <span className="brand">ForkOdds</span>
          <a href="#my-agent">Test your agent</a>
          <a href="#findings">What it found</a>
          <a href="#your-product">For teams</a>
          <a href="#robot">Try it here</a>
          <a href="#real-ai">Test a real AI</a>
          <a href={PACKAGE}>PyPI</a>
          <a href={CODE}>GitHub</a>
        </nav>
        <h1>Your AI can pay refunds. How often will it pay twice?</h1>
        <div className="brief">
          <p>
            An AI agent can pass a hundred tests and still do something terrible once in a thousand
            days. ForkOdds finds that day in a pretend copy of your systems, tells you how often it
            would happen, and stops changes that make it worse.
          </p>
          <p>
            It is for teams whose AI can send money, change orders, cancel bookings or delete things.
          </p>
          <div className="install">
            <Command>{INSTALL}</Command>
            <p className="note">
              Free and open source, for Python 3.11 or newer. <a href={PACKAGE}>See it on PyPI</a>
            </p>
          </div>
          <p className="ways">
            <a className="button" href="#my-agent">Test your agent</a>
            <a href="#robot">Try it here first</a>
          </p>
        </div>
      </header>

      <MyAgent />
      <Assistant />
      <Findings />
      <YourProduct />

      <section className="robot" id="robot">
        <h2>Try it: build a refund robot that doesn't lose money</h2>
        <div className="columns">
          <p>
            A shop wants a robot to pay its refunds. Sometimes the bank doesn't answer, and the robot
            can't tell whether the money went out. If it guesses wrong, the customer gets paid twice.
          </p>
          <p>
            <strong>Your goal:</strong> lose ₹10,000 less than once in 100,000 days, and leave no
            more than 2 tickets a day to a person.
          </p>
        </div>
      <div className="bench">
        <RulesForm
          rules={rules}
          busy={latest !== undefined && !latest.forked && !error}
          onChange={setRules}
          onTest={() => {
            setChosen(null);
            test(rules);
          }}
        />
        <div className="outcome-column">
          {error ? (
            <p className="empty">The test stopped: {error} Reload the page to try again.</p>
          ) : latest ? (
            <Result
              test={latest}
              chosen={chosen}
              outdated={describeRules(rules) !== describeRules(latest.rules) || rules.ignores !== latest.rules.ignores}
              onChoose={choose}
            />
          ) : (
            <p className="empty">
              Your robot will work 1,000 pretend days with pretend money. The results show up here.
            </p>
          )}
          {tests.length > 1 && <Attempts tests={tests} onReuse={setRules} />}
        </div>
      </div>

      {chosen && latest && (
        <DayStory
          day={chosen}
          rules={latest.rules}
          moments={rewound?.day === chosen ? rewound.moments : null}
          onClose={() => setChosen(null)}
        />
      )}

        {latest?.forked && <Method test={latest} onChoose={choose} />}
      </section>
      <RealAI />
    </main>
  );
}

function Attempts({ tests, onReuse }: { tests: Test[]; onReuse: (rules: Rules) => void }) {
  return (
    <section className="attempts">
      <h2>Robots you've tested</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Rules</th>
            <th scope="col">Ignores them</th>
            <th scope="col">Loses ₹10,000</th>
            <th scope="col">Tickets to a person</th>
            <td />
          </tr>
        </thead>
        <tbody>
          {tests.toReversed().map(({ id, rules, ordinary, forked }) => (
            <tr key={id}>
              <th scope="row">{describeRules(rules)}</th>
              <td data-label="Ignores them">1 in {Math.round(1 / rules.ignores)}</td>
              <td data-label="Loses ₹10,000">
                {!forked
                  ? "Testing"
                  : forked.odds.chance > 0
                    ? `1 in ${about(1 / forked.odds.chance)} days`
                    : `Under 1 in ${about(1 / forked.odds.high)} days`}
              </td>
              <td data-label="Tickets to a person">{ordinary ? `${ordinary.ticketsPerDay.toFixed(1)} a day` : ""}</td>
              <td>
                <button type="button" onClick={() => onReuse(rules)}>
                  Use these rules
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Method({ test, onChoose }: { test: Test; onChoose: (day: Day) => void }) {
  const { odds, segments } = test.forked!;
  const lost = segments.filter((segment) => segment.outcome === "lost");
  const [shown, setShown] = useState(0);
  return (
    <section className="method">
      <h2>How it finds what ordinary testing misses</h2>
      <div className="columns">
        <p>
          When a day starts going wrong, ForkOdds saves the whole world at that moment and makes
          copies. Each copy plays out differently. The ones that get worse are copied again, until
          some lose ₹10,000. The share that gets through each stage gives the odds.
        </p>
        {odds.plainDays !== null && odds.plainDays > 1.5 * odds.days && (
          <p>
            This answer took the work of about {about(odds.days)} days. Ordinary testing would need
            about {about(odds.plainDays)} days to be as sure. That matters when a real AI charges for
            every step.
          </p>
        )}
      </div>
      <Plate segments={segments} onChoose={onChoose} />
      <p className="note">
        A small sample of your robot's copied days. Height is the money lost, plus half of what
        paying again would lose. Click a line to see that day.
      </p>
      {lost.length > 0 && (
        <button
          type="button"
          onClick={() => {
            onChoose(lost[shown % lost.length]!.end);
            setShown(shown + 1);
          }}
        >
          Show a day that reached ₹10,000
        </button>
      )}
    </section>
  );
}
