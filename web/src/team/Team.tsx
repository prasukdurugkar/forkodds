import { useEffect, useState, type ReactNode } from "react";
import { Activity, People, Tokens } from "./Admin.tsx";
import { ask, link, type Person } from "./api.ts";
import { Join, SetUp, SignIn } from "./Doors.tsx";
import { ProjectPage, Projects } from "./Projects.tsx";
import { Agents, Refunds } from "./Refunds.tsx";
import { ResultPage } from "./ResultPage.tsx";

interface Session {
  person: Person | null;
  needs_setup: boolean;
  /** What this server also guards: refunds, payouts, or nothing. */
  guard: "" | "refund" | "payout";
}

function useRoute(): string[] {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const read = () => {
      setHash(location.hash);
      scrollTo(0, 0);
    };
    addEventListener("hashchange", read);
    return () => removeEventListener("hashchange", read);
  }, []);
  return hash
    .replace(/^#\/?/, "")
    .split("/")
    .filter(Boolean)
    .map((part) => {
      try {
        return decodeURIComponent(part);
      } catch {
        return part;
      }
    });
}

export function Team() {
  const [session, setSession] = useState<Session | null>(null);
  const [problem, setProblem] = useState("");
  const route = useRoute();
  const [page, detail] = route;

  useEffect(() => {
    ask<Session>("GET", "/session").then(setSession, (error: Error) => setProblem(error.message));
    const leave = () => setSession((old) => old && { ...old, person: null });
    addEventListener("signed-out", leave);
    return () => removeEventListener("signed-out", leave);
  }, []);

  if (problem) return <Door><p role="alert">{problem}</p></Door>;
  if (!session) return null;
  const enter = (person: Person) => {
    setSession({ ...session, person, needs_setup: false });
    if (page === "setup" || page === "join") location.hash = "#/";
  };
  if (page === "join" && detail) return <Door><Join code={detail} onDone={enter} /></Door>;
  if (session.needs_setup) return <Door><SetUp code={page === "setup" ? detail : undefined} onDone={enter} /></Door>;
  if (!session.person) return <Door><SignIn onDone={enter} /></Door>;

  const person = session.person;
  const pages: [string, string, ReactNode][] = [];
  if (session.guard) pages.push(["refunds", session.guard === "payout" ? "Payouts" : "Refunds", <Refunds person={person} />]);
  pages.push(["projects", "Projects", <Projects />]);
  if (session.guard && person.role === "admin") pages.push(["agents", "Agents", <Agents />]);
  if (person.role !== "viewer") pages.push(["tokens", "Tokens", <Tokens person={person} />]);
  if (person.role === "admin") {
    pages.push(["people", "People", <People person={person} />], ["activity", "Activity", <Activity />]);
  }
  const section = page === "results" ? "projects" : (page ?? pages[0]![0]);
  const shown =
    page === "projects" && detail ? (
      <ProjectPage key={detail} name={detail} person={person} />
    ) : page === "results" && detail ? (
      <ResultPage key={detail} id={detail} person={person} />
    ) : (
      (pages.find(([path]) => path === section)?.[2] ?? <p>There is no such page.</p>)
    );
  return (
    <div className="page team">
      <header>
        <a className="brand" href="#/">ForkOdds</a>
        <nav>
          {pages.map(([path, title]) => (
            <a key={path} href={link(path)} aria-current={section === path ? "page" : undefined}>
              {title}
            </a>
          ))}
        </nav>
        <span className="who">{person.name}</span>
        <button
          type="button"
          className="small"
          onClick={() => void ask("POST", "/sign-out").finally(() => setSession({ ...session, person: null }))}
        >
          Sign out
        </button>
      </header>
      <main>{shown}</main>
    </div>
  );
}

function Door({ children }: { children: ReactNode }) {
  return (
    <main className="door">
      <p className="brand">ForkOdds</p>
      {children}
    </main>
  );
}
