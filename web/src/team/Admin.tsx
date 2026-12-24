import { useRef, useState, type SubmitEvent } from "react";
import { Command } from "../Command.tsx";
import { ask, useAsk, when, type Person, type Role, type Token } from "./api.ts";

const ROLES: Record<Role, string> = {
  admin: "Admin: also manages people",
  member: "Member: also makes tokens",
  viewer: "Viewer: reads results",
};

/** Run a change, show what went wrong, and refresh. A second click while it runs does nothing. */
export function useChange(reload: () => Promise<void>) {
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const change = async <T,>(work: () => Promise<T>): Promise<T | null> => {
    if (running.current) return null;
    running.current = true;
    setBusy(true);
    setProblem("");
    try {
      const result = await work();
      await reload();
      return result;
    } catch (error) {
      setProblem((error as Error).message);
      return null;
    } finally {
      running.current = false;
      setBusy(false);
    }
  };
  return { change, busy, problem: problem && <p className="problem" role="alert">{problem}</p> };
}

/** Shown above data that was loaded earlier, when loading it again failed. */
export function Old({ problem }: { problem?: string }) {
  if (!problem) return null;
  return <p className="problem" role="alert">{problem} What you see here may be out of date.</p>;
}

export function Tokens({ person }: { person: Person }) {
  const { data, problem, reload } = useAsk<Token[]>("/tokens");
  const { change, busy, problem: failed } = useChange(reload);
  const [made, setMade] = useState("");
  const add = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const name = String(new FormData(form).get("name"));
    const result = await change(() => ask<{ token: string }>("POST", "/tokens", { name }));
    if (result) {
      setMade(result.token);
      form.reset();
    }
  };
  if (problem && !data) return <p role="alert">{problem}</p>;
  return (
    <>
      <h1>Tokens</h1>
      <p className="lead">A token lets a build system send results and read earlier ones. It can't do anything else.</p>
      <form className="row" onSubmit={(event) => void add(event)}>
        <label>
          <span className="field">Name</span>
          <input name="name" placeholder="GitHub Actions" maxLength={100} required />
        </label>
        <button className="primary" disabled={busy}>Make token</button>
      </form>
      {failed}
      <Old problem={problem} />
      {made && (
        <section className="secret">
          <h2>Copy your token now</h2>
          <p>It won't be shown again. Keep it with your build system's secrets, as FORKODDS_TEAM_TOKEN.</p>
          <Command>{made}</Command>
        </section>
      )}
      {data && data.length > 0 && (
        <table>
          <thead>
            <tr>
              <th scope="col">Name</th><th scope="col">Made by</th><th scope="col">Made</th>
              <th scope="col">Last used</th><td />
            </tr>
          </thead>
          <tbody>
            {data.map((token) => (
              <tr key={token.id}>
                <th scope="row">{token.name}</th>
                <td data-label="Made by">{token.owner}</td>
                <td data-label="Made">{when(token.created)}</td>
                <td data-label="Last used">{token.used ? when(token.used) : "Never"}</td>
                <td>
                  {(person.role === "admin" || token.person === person.id) && (
                    <button
                      type="button"
                      onClick={() => {
                        if (confirm(`Delete “${token.name}”? Whatever uses it stops working.`)) {
                          void change(() => ask("DELETE", `/tokens/${token.id}`));
                        }
                      }}
                    >
                      Delete
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

export function People({ person }: { person: Person }) {
  const { data, problem, reload } = useAsk<Person[]>("/people");
  const { change, busy, problem: failed } = useChange(reload);
  const [invited, setInvited] = useState<{ name: string; code: string } | null>(null);
  const add = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const given = Object.fromEntries(new FormData(form)) as { name: string };
    const result = await change(() => ask<{ code: string }>("POST", "/people", given));
    if (result) {
      setInvited({ name: given.name, code: result.code });
      form.reset();
    }
  };
  const renew = async (someone: Person) => {
    const result = await change(() => ask<{ code: string }>("POST", `/people/${someone.id}/link`));
    if (result) setInvited({ name: someone.name, code: result.code });
  };
  if (problem && !data) return <p role="alert">{problem}</p>;
  return (
    <>
      <h1>People</h1>
      <form className="row" onSubmit={(event) => void add(event)}>
        <label><span className="field">Name</span><input name="name" maxLength={100} required /></label>
        <label><span className="field">Email</span><input name="email" type="email" required /></label>
        <label>
          <span className="field">Can do</span>
          <select name="role" defaultValue="member">
            {(["viewer", "member", "admin"] as const).map((role) => (
              <option key={role} value={role}>{ROLES[role]}</option>
            ))}
          </select>
        </label>
        <button className="primary" disabled={busy}>Invite</button>
      </form>
      {failed}
      <Old problem={problem} />
      {invited && (
        <section className="secret">
          <h2>Send this link to {invited.name}</h2>
          <p>ForkOdds doesn't send email. The link works once, for 7 days. Anyone who has it can use it.</p>
          <Command>{`${location.origin}/#/join/${invited.code}`}</Command>
        </section>
      )}
      {data && (
        <table>
          <thead>
            <tr><th scope="col">Name</th><th scope="col">Email</th><th scope="col">Can do</th><td /></tr>
          </thead>
          <tbody>
            {data.map((someone) => (
              <tr key={someone.id}>
                <th scope="row">
                  {someone.name}
                  {!someone.active ? " (removed)" : someone.joined ? "" : " (invited)"}
                </th>
                <td data-label="Email">{someone.email}</td>
                <td data-label="Can do">
                  {someone.active && (
                    <select
                      aria-label={`What ${someone.name} can do`}
                      value={someone.role}
                      onChange={(event) =>
                        void change(() => ask("PATCH", `/people/${someone.id}`, { role: event.target.value }))
                      }
                    >
                      {(["viewer", "member", "admin"] as const).map((role) => (
                        <option key={role} value={role}>{ROLES[role]}</option>
                      ))}
                    </select>
                  )}
                </td>
                <td className="actions">
                  {someone.active ? (
                    <>
                      <button type="button" disabled={busy} onClick={() => void renew(someone)}>
                        {someone.joined ? "New password link" : "New invitation"}
                      </button>
                      {someone.id !== person.id && (
                        <button
                          type="button"
                          onClick={() => {
                            if (confirm(`Remove ${someone.name}? Their tokens stop working too.`)) {
                              void change(() => ask("PATCH", `/people/${someone.id}`, { active: false }));
                            }
                          }}
                        >
                          Remove
                        </button>
                      )}
                    </>
                  ) : (
                    <button
                      type="button"
                      onClick={() => void change(() => ask("PATCH", `/people/${someone.id}`, { active: true }))}
                    >
                      Let back in
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

export function Activity() {
  const { data, problem } = useAsk<{ at: number; who: string; did: string }[]>("/history");
  if (problem) return <p role="alert">{problem}</p>;
  return (
    <>
      <h1>Activity</h1>
      <p className="lead">Who changed what. Nobody can edit this list here.</p>
      <table>
        <thead><tr><th scope="col">When</th><th scope="col">Who</th><th scope="col">What</th></tr></thead>
        <tbody>
          {data?.map((line, i) => (
            <tr key={i}>
              <th scope="row">{when(line.at)}</th>
              <td data-label="Who">{line.who}</td>
              <td data-label="What">{line.did}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
