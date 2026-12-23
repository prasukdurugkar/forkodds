import { useState } from "react";
import { link, short, useAsk, VERDICTS, when, type Person, type Project, type Result } from "./api.ts";
import { Command } from "../Command.tsx";
import { History, Strip } from "./History.tsx";

export function Projects() {
  const { data, problem } = useAsk<Project[]>("/projects");
  if (problem) return <p role="alert">{problem}</p>;
  if (!data) return null;
  if (!data.length) return <Empty />;
  return (
    <>
      <h1>How often could your agents do real harm?</h1>
      <ul className="projects">
        {data.map((project) => (
          <li key={project.project}>
            <a href={link("projects", project.project)}>
              <h2>{project.project}</h2>
              <p className="odds">{short(project)}</p>
              <Judgement result={project} />
              <Strip results={project.recent} />
              <p className="note">
                {project.disaster}. {project.tests} {project.tests === 1 ? "test" : "tests"}, last on {when(project.received)}
                {project.branch && ` from ${project.branch}`}
              </p>
            </a>
          </li>
        ))}
      </ul>
    </>
  );
}

function Empty() {
  return (
    <section className="start">
      <h1>Send your first test</h1>
      <p>Results show up here for the whole team. ForkOdds runs next to your agent, and sends only the report.</p>
      <ol>
        <li>
          <h2>Make a token</h2>
          <p>On the <a href="#/tokens">Tokens page</a>. Members and admins can.</p>
        </li>
        <li>
          <h2>Tell your build system where to send results</h2>
          <Command>{`FORKODDS_TEAM_URL=${location.origin}\nFORKODDS_TEAM_TOKEN=your token`}</Command>
        </li>
        <li>
          <h2>Run a test</h2>
          <Command>forkodds test --send</Command>
        </li>
      </ol>
    </section>
  );
}

export function Judgement({ result }: { result: Result }) {
  if (!result.verdict) return <span className="judged">No limit set</span>;
  return <span className={`judged ${result.verdict}`}>{VERDICTS[result.verdict]}</span>;
}

export function ProjectPage({ name, person }: { name: string; person: Person }) {
  const { data, problem } = useAsk<Result[]>(`/results?project=${encodeURIComponent(name)}`);
  const [branch, setBranch] = useState("");
  if (problem) return <p role="alert">{problem}</p>;
  if (!data) return null;
  if (!data.length) return <p>This project has no results.</p>;
  const branches = [...new Set(data.map((result) => result.branch))].filter(Boolean).sort();
  const shown = data.filter((result) => !branch || result.branch === branch);
  const latest = shown[0]!;
  return (
    <>
      <p className="trail"><a href="#/projects">Projects</a></p>
      <div className="title">
        <h1>{name}</h1>
        {branches.length > 1 && (
          <label>
            Branch{" "}
            <select value={branch} onChange={(event) => setBranch(event.target.value)}>
              <option value="">All</option>
              {branches.map((each) => <option key={each}>{each}</option>)}
            </select>
          </label>
        )}
      </div>
      <p className="lead">{latest.headline}. {latest.judgement}</p>
      {shown.length > 1 && <History results={shown.toReversed()} />}
      <h2>Every test</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Sent</th>
            <th scope="col">Disaster</th>
            <th scope="col">Result</th>
            <th scope="col">Branch</th>
            <th scope="col">Version</th>
            <th scope="col">AI</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((result) => (
            <tr key={result.id}>
              <th scope="row"><a href={link("results", result.id)}>{when(result.received)}</a></th>
              <td data-label="Disaster">{short(result)}</td>
              <td data-label="Result"><Judgement result={result} /></td>
              <td data-label="Branch">{result.branch || "Unknown"}</td>
              <td data-label="Version">{result.version.slice(0, 8) || "Unknown"}</td>
              <td data-label="AI">{result.model}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {data.length >= 200 && <p className="note">Only the newest 200 tests are shown.</p>}
      {person.role === "viewer" ? null : (
        <p className="note">
          To stop a change that makes the agent worse, run{" "}
          <code>forkodds test --send --compare-with main</code> on every pull request.
        </p>
      )}
    </>
  );
}
