import { useState } from "react";
import { ask, link, short, useAsk, when, type Change, type FullResult, type Person, type Result } from "./api.ts";

export function ResultPage({ id, person }: { id: string; person: Person }) {
  const { data, problem } = useAsk<FullResult>(`/results/${encodeURIComponent(id)}`);
  const [failed, setFailed] = useState("");
  if (problem) return <p role="alert">{problem}</p>;
  if (!data) return null;
  const remove = async () => {
    if (!confirm("Delete this result for everyone? This can't be undone.")) return;
    try {
      await ask("DELETE", `/results/${data.id}`);
      location.hash = link("projects", data.project);
    } catch (error) {
      setFailed((error as Error).message);
    }
  };
  return (
    <>
      <p className="trail">
        <a href="#/projects">Projects</a> / <a href={link("projects", data.project)}>{data.project}</a>
      </p>
      <h1>{data.headline}</h1>
      {data.judgement && <p className={`judgement ${data.verdict}`}>{data.judgement}</p>}
      <p className="lead">{data.summary}</p>
      <p>
        <a className="button" href={`/results/${data.id}/report`} target="_blank" rel="noopener">
          See what went wrong, step by step
        </a>
      </p>
      <Compare result={data} />
      <h2>Details</h2>
      <dl className="facts">
        <div><dt>Sent</dt><dd>{when(data.received)}, with the token “{data.sender}”</dd></div>
        <div><dt>Branch</dt><dd>{data.branch || "Unknown"}</dd></div>
        <div><dt>Version</dt><dd>{data.version || "Unknown"}</dd></div>
        <div><dt>AI</dt><dd>{data.model}</dd></div>
        <div>
          <dt>Ordinary runs</dt>
          <dd>
            {data.runs.toLocaleString("en")}: {data.disasters.toLocaleString("en")} ended in the disaster, and{" "}
            {data.some_loss.toLocaleString("en")} did less harm
          </dd>
        </div>
        <div><dt>Forked runs</dt><dd>{data.forked_runs.toLocaleString("en")}</dd></div>
      </dl>
      {data.report.remarks.map((remark) => <p key={remark} className="note">{remark}</p>)}
      {person.role === "admin" && (
        <p><button type="button" className="small" onClick={() => void remove()}>Delete this result</button></p>
      )}
      {failed && <p className="problem" role="alert">{failed}</p>}
    </>
  );
}

function Compare({ result }: { result: FullResult }) {
  const { data } = useAsk<Result[]>(`/results?project=${encodeURIComponent(result.project)}`);
  const earlier = (data ?? []).filter((other) => other.id < result.id);
  const usual = earlier.find((other) => ["main", "master"].includes(other.branch)) ?? earlier[0];
  const [chosen, setChosen] = useState<number | null>(null);
  const before = chosen ?? usual?.id;
  if (!before) return null;
  return (
    <section className="compare">
      <label>
        <span className="field">Compared with</span>{" "}
        <select value={before} onChange={(event) => setChosen(Number(event.target.value))}>
          {earlier.map((other) => (
            <option key={other.id} value={other.id}>
              {when(other.received)}, {other.branch || "unknown branch"}: {short(other)}
            </option>
          ))}
        </select>
      </label>
      <Difference before={before} after={result.id} />
    </section>
  );
}

function Difference({ before, after }: { before: number; after: number }) {
  const { data, problem } = useAsk<Change>(`/compare?before=${before}&after=${after}`);
  if (problem) return <p role="alert">{problem}</p>;
  if (!data) return null;
  return (
    <>
      <h2 className={data.change}>{data.headline}</h2>
      {data.reasons.map((reason) => <p key={reason}>{reason}</p>)}
      {data.change === "unclear" && (
        <p className="note">Any difference is small enough to be luck. A longer test can tell more.</p>
      )}
      {!data.same_setup && (
        <p className="note">The test itself also changed, so part of the difference may come from that.</p>
      )}
    </>
  );
}
