import { useEffect, useState, type SubmitEvent } from "react";
import { Command } from "../Command.tsx";
import { Old, useChange } from "./Admin.tsx";
import { ask, useAsk, when, type Person } from "./api.ts";

type State = "waiting" | "sending" | "unknown" | "unclear" | "done" | "refused" | "denied";

interface Refund {
  id: number;
  payment: string;
  money: string;
  state: State;
  why: string;
  agent: string;
  claim: string;
  asked: number;
  changed: number;
  repeats: number;
  decided: string;
  watched: boolean;
  /** Where the company itself waits for a person, or nothing. */
  place: string;
  /** What it says on the bank statement, for payouts. */
  about: string;
  /** The company's own number for it. */
  refund: string;
  earlier: { id: number; money: string; state: State; asked: number }[];
}

/** What the guard looks after. It is one of these at a time. */
type Thing = "refund" | "payout";

interface Overview {
  company: string;
  thing: Thing;
  test_key: boolean;
  only_watch: boolean;
  stopped: boolean;
  rules: string[];
  waiting: Refund[];
  latest: Refund[];
  totals: { sent: number; sent_amount: string; repeated: number; repeated_amount: string }[];
  changed_line: number | null;
  /** Only while somebody tries the guard out with a pretend company. */
  customers: Customer[] | null;
}

interface Customer {
  payment: string;
  reason: string;
  owed: string;
  got: string;
  too_much: boolean;
}

const STATES: Record<State, string> = {
  waiting: "Waits for you",
  sending: "Being sent",
  unknown: "Finding out",
  unclear: "Needs a look",
  done: "Sent",
  refused: "Turned down",
  denied: "You said no",
};
const REFRESH = 10_000;
/** The words that differ between money that goes back and money that goes out. */
const WORDS = {
  refund: {
    total: "Refunded in 30 days", whom: "Payment", customer: "Customer",
    send: (money: string) => `Refund ${money}`,
    ask: (money: string) => `Send ${money} back?`,
    sure: (money: string, whom: string) => `Send ${money} back for ${whom}?`,
    earlier: "Earlier for this payment:",
  },
  payout: {
    total: "Paid out in 30 days", whom: "Person", customer: "Person",
    send: (money: string) => `Pay ${money}`,
    ask: (money: string) => `Pay ${money}?`,
    sure: (money: string, whom: string) => `Pay ${money} to ${whom}?`,
    earlier: "Earlier for this person:",
  },
};

export function Refunds({ person }: { person: Person }) {
  const { data, problem, reload } = useAsk<Overview>("/refunds");
  const { change, busy, problem: failed } = useChange(reload);
  const [open, setOpen] = useState(0);
  useEffect(() => {
    const again = setInterval(() => void reload(), REFRESH);
    return () => clearInterval(again);
  }, [reload]);
  if (problem && !data) return <p role="alert">{problem}</p>;
  if (!data) return null;
  const may = person.role !== "viewer";
  const decide = (id: number, choice: string) => void change(() => ask("POST", `/refunds/${id}`, { choice }));
  const count = data.waiting.length;
  const { thing } = data;
  const words = WORDS[thing];
  return (
    <>
      {data.customers && <Play customers={data.customers} company={data.company} thing={thing} reload={reload} />}
      <div className="title">
        <h1>{count ? `${count} ${count === 1 ? `${thing} needs` : `${thing}s need`} your decision` : `No ${thing} needs you`}</h1>
        {may && !data.only_watch && (
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              const text = data.stopped
                ? `Let ${thing}s go out again?`
                : `Hold every new ${thing} until you let them go again?`;
              if (confirm(text)) void change(() => ask("POST", "/refunds/switch", { stopped: !data.stopped }));
            }}
          >
            {data.stopped ? `Let ${thing}s go again` : `Hold all ${thing}s`}
          </button>
        )}
      </div>
      {data.stopped && <p className="notice">All new {thing}s are held. Each one waits here until somebody agrees.</p>}
      {data.only_watch && (
        <p className="notice">
          The guard only watches. Everything goes to {data.company} as it is, and the list says what the guard would
          have stopped. Take <code>only_watch</code> out of your settings to turn it on.
        </p>
      )}
      {data.changed_line !== null && (
        <p className="problem" role="alert">
          Somebody changed the log outside of this page, from line {data.changed_line} on. Don't rely on it.
        </p>
      )}
      {failed}
      <Old problem={problem} />
      {data.waiting.map((refund) => (
        <Decision
          key={refund.id}
          refund={refund}
          thing={thing}
          company={data.company}
          may={may}
          busy={busy}
          decide={decide}
        />
      ))}

      {data.totals.length > 0 && (
        <dl className="sums">
          {data.totals.map((total) => (
            <div key={total.sent_amount + total.repeated_amount}>
              <div>
                <dt>{words.total}</dt>
                <dd>{total.sent_amount}</dd>
                <dd className="note">{total.sent} {total.sent === 1 ? thing : `${thing}s`}</dd>
              </div>
              <div>
                <dt>Asked for again, and not sent twice</dt>
                <dd>{total.repeated_amount}</dd>
                <dd className="note">{total.repeated} {total.repeated === 1 ? thing : `${thing}s`}</dd>
              </div>
            </div>
          ))}
        </dl>
      )}
      {data.totals.some((total) => total.repeated > 0) && (
        <p className="notice">
          The guard helped, but your agent still has the fault: it asks twice.{" "}
          {data.customers ? "With your own agent, make" : "Make"} a test of it, in the folder with your agent's
          settings: <code>forkodds save --from-guard forkodds-team</code>. The last word is the guard's data folder.
          Only the amount is copied, and nothing about the customer.
        </p>
      )}

      {data.latest.length ? (
        <>
          <div className="title">
            <h2>Latest {thing}s</h2>
            <a href="/refunds.csv">Download the log</a>
          </div>
          <table className="refunds">
            <thead>
              <tr>
                <th scope="col">Asked</th><th scope="col">Amount</th><th scope="col">{words.whom}</th>
                <th scope="col">Agent</th><th scope="col">What happened</th><td />
              </tr>
            </thead>
            <tbody>
              {data.latest.map((refund) => (
                <Row key={refund.id} refund={refund} thing={thing} open={open === refund.id}
                  agree={may ? () => decide(refund.id, "agree") : undefined}
                  toggle={() => setOpen(open === refund.id ? 0 : refund.id)} />
              ))}
            </tbody>
          </table>
        </>
      ) : (
        <Start company={data.company} thing={thing} admin={person.role === "admin"} />
      )}
      {!data.only_watch && (
        <section className="holds">
          <h2>When a person is asked</h2>
          <p>The guard holds a {thing} if:</p>
          <ul>{data.rules.map((rule) => <li key={rule}>{rule}</li>)}</ul>
          <p className="note">
            Change these under <code>[guard]</code> in your settings file, then start the guard again.
            {data.test_key && ` It uses a test key of ${data.company}, so no real money moves.`}
          </p>
        </section>
      )}
    </>
  );
}

/** Be the careless agent: the quickest way to see what the guard is for. */
function Play(props: { customers: Customer[]; company: string; thing: Thing; reload: () => Promise<void> }) {
  const { customers, company, thing, reload } = props;
  const words = WORDS[thing];
  const [chosen, setChosen] = useState(customers[0]!.payment);
  const [silent, setSilent] = useState(true);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ id: number; how: string; what: string; payment: string }[]>([]);
  const [problem, setProblem] = useState("");
  const customer = customers.find((each) => each.payment === chosen)!;
  const mine = said.filter((line) => line.payment === chosen);
  const send = async (guard: boolean) => {
    setBusy(true);
    setProblem("");
    try {
      const answer = await ask<{ said: string; did: string }>("POST", "/refunds/play", {
        payment: chosen, silent, guard,
      });
      const how = guard ? "Through the guard" : "Without the guard";
      setSaid((old) => [...old, { id: old.length, how, what: answer.said, payment: chosen }]);
      await reload();
    } catch (error) {
      setProblem((error as Error).message);
    }
    setBusy(false);
  };
  return (
    <section className="play">
      <h1>Play a careless agent</h1>
      <p className="lead">
        This {company} is a pretend one. {thing === "payout" ? "Pay a person" : "Refund a customer"} without the guard
        while the answer gets lost, then ask again, like an agent would. Then do the same with another{" "}
        {words.customer.toLowerCase()}, through the guard.
      </p>
      <div className="row">
        <label>
          <span className="field">{words.customer}</span>
          <select value={chosen} onChange={(event) => setChosen(event.target.value)}>
            {customers.map((each) => (
              <option key={each.payment} value={each.payment}>{each.owed}, {each.reason}</option>
            ))}
          </select>
        </label>
        <label className="tick">
          <input type="checkbox" checked={silent} onChange={(event) => setSilent(event.target.checked)} />
          The answer gets lost on the way
        </label>
      </div>
      <div className="choices">
        <button type="button" disabled={busy} onClick={() => void send(false)}>
          {words.send(customer.owed)} without the guard
        </button>
        <button type="button" className="primary" disabled={busy} onClick={() => void send(true)}>
          {words.send(customer.owed)} through the guard
        </button>
      </div>
      {problem && <p className="problem" role="alert">{problem}</p>}
      <div aria-live="polite">
        <p className={customer.too_much ? "got wrong" : "got"}>
          The {words.customer.toLowerCase()} got {customer.got} and is owed {customer.owed}
          {customer.too_much && ". That is too much, and it is gone"}
        </p>
        {busy && <p className="note">Asking…</p>}
        <ol>
          {mine.map((line) => <li key={line.id}><b>{line.how}:</b> {line.what}</li>)}
        </ol>
      </div>
    </section>
  );
}

function Decision(props: {
  refund: Refund;
  thing: Thing;
  company: string;
  may: boolean;
  busy: boolean;
  decide: (id: number, choice: string) => void;
}) {
  const { refund, thing, company, may, busy, decide } = props;
  const words = WORDS[thing];
  const unclear = refund.state === "unclear";
  const choices: [string, string, string][] = refund.place
    ? [
        ["no_refund", `It was refused at ${company}`, `Did somebody refuse this ${thing} at ${company}, under ${refund.place}? If it only still waits there, it can be approved later, and the customer could be paid twice.`],
      ]
    : unclear
    ? [
        ["went_through", "It went through", `${company} shows this ${thing} of ${refund.money}?`],
        ["no_refund", `There is no ${thing}`, `${company} shows no ${thing} of ${refund.money}? The agent can then send it again.`],
      ]
    : [
        ["agree", words.send(refund.money), words.sure(refund.money, refund.payment)],
        ["no", "Say no", `Say no to this ${thing} of ${refund.money}? You can still change your mind, under Latest ${thing}s.`],
      ];
  return (
    <section className="decision">
      <div>
        <h2>{refund.place ? `${company} waits for your approval of ${refund.money}` : unclear ? `Did ${refund.money} go out?` : words.ask(refund.money)}</h2>
        <p>{refund.why}</p>
        <p className="note">
          {refund.agent} asked on {when(refund.asked)}, for {refund.payment}
          {refund.claim && `, ${thing === "payout" ? "reference" : "claim"} ${refund.claim}`}
          {refund.about && `. On the bank statement: ${refund.about}`}.
        </p>
        {refund.earlier.length > 0 && (
          <p className="note">
            {words.earlier}{" "}
            {refund.earlier.map((e) => `${e.money} on ${when(e.asked)} (${STATES[e.state].toLowerCase()})`).join(", ")}.
          </p>
        )}
      </div>
      {may ? (
        <div className="choices">
          {choices.map(([choice, label, sure], i) => (
            <button
              key={choice}
              type="button"
              className={i === 0 ? "primary" : ""}
              disabled={busy}
              onClick={() => {
                if (confirm(sure)) decide(refund.id, choice);
              }}
            >
              {label}
            </button>
          ))}
        </div>
      ) : (
        <p className="note">A member or an admin can decide.</p>
      )}
    </section>
  );
}

function Row(props: { refund: Refund; thing: Thing; open: boolean; toggle: () => void; agree?: () => void }) {
  const { refund, thing, open, toggle, agree } = props;
  const said = refund.state === "denied" ? `${refund.decided} said no` : STATES[refund.state];
  return (
    <>
      <tr>
        <th scope="row">{day(refund.asked)}</th>
        <td data-label="Amount">{refund.money}</td>
        <td data-label={WORDS[thing].whom} className="id">{refund.payment}</td>
        <td data-label="Agent">{refund.agent}</td>
        <td data-label="What happened">
          {said}
          {refund.repeats > 0 && `, asked again ${refund.repeats === 1 ? "once" : `${refund.repeats} times`}`}
          {refund.watched && refund.why && <span className="note"> Would have been held: {refund.why}</span>}
        </td>
        <td><button type="button" aria-expanded={open} onClick={toggle}>{open ? "Close" : "Steps"}</button></td>
      </tr>
      {open && <tr className="story"><td colSpan={6}><Story key={refund.changed} refund={refund} thing={thing} agree={agree} /></td></tr>}
    </>
  );
}

/** Short, because these are from the last days. */
function day(seconds: number): string {
  return new Date(seconds * 1000).toLocaleString("en", {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
}

function Story({ refund, thing, agree }: { refund: Refund; thing: Thing; agree?: () => void }) {
  const words = WORDS[thing];
  const { data, problem } = useAsk<{ id: number; at: number; who: string; did: string }[]>(`/refunds/${refund.id}`);
  if (problem) return <p role="alert">{problem}</p>;
  return (
    <>
      <ol>
        {data?.map((line) => (
          <li key={line.id}>{day(line.at)}: {line.who === "guard" ? "the guard" : line.who} {line.did}.</li>
        ))}
      </ol>
      {refund.refund && <p className="note">Its number there: {refund.refund}</p>}
      {refund.state === "denied" && agree && (
        <p>
          <button type="button" onClick={() => {
            if (confirm(words.sure(refund.money, refund.payment).replace("?", " after all?"))) agree();
          }}
          >
            {words.send(refund.money)} after all
          </button>
        </p>
      )}
    </>
  );
}

function Start({ company, thing, admin }: { company: string; thing: Thing; admin: boolean }) {
  return (
    <section className="start">
      <h2>Connect your agent</h2>
      <p>
        Your agent talks to this guard instead of {company}. The guard keeps your {company} key, and makes sure that no
        {" "}{thing} goes out twice.
      </p>
      {admin ? <p><a href="#/agents">Make a key for your agent</a></p> : <p>An admin can make a key for your agent.</p>}
    </section>
  );
}

interface Agent {
  id: number;
  name: string;
  created: number;
  used: number | null;
}

export function Agents() {
  const { data, problem, reload } = useAsk<Agent[]>("/agents");
  const { data: guard, problem: unknown } = useAsk<Overview>("/refunds");
  const { change, busy, problem: failed } = useChange(reload);
  const [made, setMade] = useState("");
  const add = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const name = String(new FormData(form).get("name"));
    const result = await change(() => ask<{ key: string }>("POST", "/agents", { name }));
    if (result) {
      setMade(result.key);
      form.reset();
    }
  };
  if (problem && !data) return <p role="alert">{problem}</p>;
  if (!guard) return unknown ? <p role="alert">{unknown}</p> : null;
  return (
    <>
      <h1>Agents</h1>
      <p className="lead">
        Each agent gets its own key. It only works here, and only for{" "}
        {guard.thing === "payout" ? "payouts and looking them up" : "refunds and looking payments up"}. Take your real{" "}
        {guard.company} key away from the agent.
      </p>
      <form className="row" onSubmit={(event) => void add(event)}>
        <label>
          <span className="field">Name</span>
          <input name="name" placeholder="Support bot" maxLength={100} required />
        </label>
        <button className="primary" disabled={busy}>Make key</button>
      </form>
      {failed}
      <Old problem={problem} />
      {made && (
        <section className="secret">
          <h2>Copy the key now</h2>
          <p>It won't be shown again.</p>
          <Command>{made}</Command>
          <h2>Then change two lines in your agent</h2>
          <Command>{lines(guard.company, made)}</Command>
          <p className="note">
            {guard.thing === "payout"
              ? "Send the number of the invoice or the pay slip along as shown. Then the guard never pays it twice, however late somebody asks again."
              : "If your agent knows a ticket or claim number, send it along as shown. Then the guard can tell a second rightful refund from a repeat."}
          </p>
        </section>
      )}
      {data && data.length > 0 && (
        <table>
          <thead>
            <tr><th scope="col">Name</th><th scope="col">Made</th><th scope="col">Last used</th><td /></tr>
          </thead>
          <tbody>
            {data.map((agent) => (
              <tr key={agent.id}>
                <th scope="row">{agent.name}</th>
                <td data-label="Made">{when(agent.created)}</td>
                <td data-label="Last used">{agent.used ? when(agent.used) : "Never"}</td>
                <td>
                  <button
                    type="button"
                    onClick={() => {
                      if (confirm(`Delete the key of “${agent.name}”? It can't send any ${guard.thing} then.`)) {
                        void change(() => ask("DELETE", `/agents/${agent.id}`));
                      }
                    }}
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

function lines(company: string, key: string): string {
  const here = location.origin;
  if (company === "RazorpayX") {
    return `client = httpx.Client(base_url="${here}", auth=("agent", "${key}"))

client.post("/v1/payouts", json={
    "account_number": account, "fund_account_id": person, "amount": paise, "currency": "INR",
    "mode": "IMPS", "purpose": "payout", "reference_id": invoice,
}, headers={"X-Payout-Idempotency": invoice})`;
  }
  if (company === "Shopify") {
    return `client = httpx.Client(base_url="${here}", headers={"X-Shopify-Access-Token": "${key}"})

money = {"orderId": order, "gateway": gateway, "kind": "REFUND", "amount": "24.00"}
client.post("/admin/api/2026-10/graphql.json", json={
    "query": """mutation ($input: RefundInput!, $key: String!) {
      refundCreate(input: $input) @idempotent(key: $key) {
        refund { id } userErrors { message }
      }
    }""",
    "variables": {"key": ticket, "input": {
        "orderId": order, "note": f"claim: {ticket}", "transactions": [money],
    }},
})`;
  }
  return company === "Stripe"
    ? `stripe.api_key = "${key}"
stripe.api_base = "${here}"

stripe.Refund.create(payment_intent=payment, amount=amount, metadata={"claim": ticket})`
    : `client = razorpay.Client(
    auth=("agent", "${key}"),
    base_url="${here}",
)

client.payment.refund(payment, {"amount": amount, "notes": {"claim": ticket}})`;
}
