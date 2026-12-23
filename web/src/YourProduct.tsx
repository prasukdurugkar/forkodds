import dashboard from "./dashboard.jpg";
import { INSTALL } from "./code.ts";
import { Command } from "./Command.tsx";

const SETTINGS = `[agent]
start = "python my_agent.py"

[tools.refund_order]
does = "act"
case = "order_id"
amount = "amount"
right = "refund"      # the right total for each case
no_answer = 0.02      # 2 in 100 calls time out`;

const LEARNED = `Tool             Calls           No answer               Error
refund_order     3,073          95 (3.11%)          35 (1.15%)

After no answer from refund_order, your agent sent exactly
the same call again 52 of 95 times. If that tool acts twice,
this is already costing you.`;

const FOUND = `A disaster in about 1 in 39 runs
The disaster: ₹1,000 is lost to wrong refunds. The true number
is very likely between 1 in 55 and 1 in 28 runs. At 500 runs a
day, that's about 13 a day.
Failed: more often than your limit of 1 in 1,000.`;

/** The steps a company takes. The outputs are from a real session with a small example robot. */
export function YourProduct() {
  return (
    <section className="product" id="your-product">
      <h2>For teams: any agent, any tools, every release</h2>
      <p className="lead">
        Your agent stays as it is, in any language. ForkOdds stands between it and the world,
        with pretend copies of your systems. Connect it without its real addresses and keys, so that
        a mistake in the setup can't reach the real ones.
      </p>
      <ol className="steps-list">
        <li>
          <div>
            <h3>Install it, and say what your tools do</h3>
            <p>
              Give ForkOdds the tool list you already have, from OpenAI, Anthropic, MCP or OpenAPI. It
              writes a settings file, and you correct it. No code.
            </p>
          </div>
          <div>
            <Command>{INSTALL}</Command>
            <Command>forkodds init --tools tools.json</Command>
            <Command>{SETTINGS}</Command>
          </div>
        </li>
        <li>
          <div>
            <h3>Learn from your own logs</h3>
            <p>It counts how often each tool really fails, and whether your agent already acts twice.</p>
          </div>
          <div>
            <Command>forkodds learn logs.jsonl</Command>
            <pre className="output" tabIndex={0}>{LEARNED}</pre>
          </div>
        </li>
        <li>
          <div>
            <h3>Get the odds, and see what went wrong</h3>
            <p>The report shows each disaster step by step, with what the AI couldn't see.</p>
          </div>
          <div>
            <Command>forkodds test</Command>
            <pre className="output" tabIndex={0}>{FOUND}</pre>
          </div>
        </li>
        <li>
          <div>
            <h3>Never ship the same mistake again</h3>
            <p>
              Save each disaster next to your code. Every later test plays the same bad luck again. On
              a pull request, the build fails if a saved disaster comes back, or if the agent got
              clearly worse.
            </p>
          </div>
          <div>
            <Command>forkodds save forkodds-reports/my-report.json</Command>
            <Command>forkodds test --compare-with main --send</Command>
          </div>
        </li>
        <li>
          <div>
            <h3>Share it with your team</h3>
            <p>
              A dashboard on your own server shows every agent, every version and every mistake. It
              has sign-in, roles and a list of who did what. It needs no AI key.
            </p>
          </div>
          <div>
            <Command>forkodds team</Command>
            <img
              className="shot"
              src={dashboard}
              width={1280}
              height={800}
              loading="lazy"
              alt="The dashboard. A chart shows the odds of a disaster falling over seven tests."
            />
            <p className="note">Sample data.</p>
          </div>
        </li>
      </ol>
    </section>
  );
}
