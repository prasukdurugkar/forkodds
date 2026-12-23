import { useEffect, useState, type SubmitEvent, type ReactNode } from "react";
import { ask, type Person } from "./api.ts";

type Done = (person: Person) => void;

export function SignIn({ onDone }: { onDone: Done }) {
  return (
    <Form title="Sign in" button="Sign in" path="/sign-in" onDone={onDone}>
      <Field name="email" label="Email" type="email" complete="username" />
      <Field name="password" label="Password" type="password" complete="current-password" />
      <p className="note">Lost your password? An admin can make you a new link under People.</p>
    </Form>
  );
}

export function SetUp({ code, onDone }: { code: string | undefined; onDone: Done }) {
  if (!code) {
    return (
      <>
        <h1>Set up this dashboard</h1>
        <p>Open the setup link that <code>forkodds team</code> printed where it was started.</p>
      </>
    );
  }
  return (
    <Form title="Make the first account" button="Create account" path="/setup" extra={{ code }} onDone={onDone}>
      <p>You will be the admin. You can invite your team next.</p>
      <Field name="name" label="Name" complete="name" />
      <Field name="email" label="Email" type="email" complete="username" />
      <NewPassword />
    </Form>
  );
}

export function Join({ code, onDone }: { code: string; onDone: Done }) {
  const [person, setPerson] = useState<{ name: string; email: string } | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    ask<{ name: string; email: string }>("POST", "/invited", { code }).then(setPerson, (error: Error) =>
      setProblem(error.message),
    );
  }, [code]);
  if (problem) {
    return (
      <>
        <h1>This link doesn't work</h1>
        <p>{problem}</p>
        <p><a href="#/">Go to the sign-in page</a></p>
      </>
    );
  }
  if (!person) return null;
  return (
    <Form title={`Welcome, ${person.name}`} button="Save password" path="/join" extra={{ code }} onDone={onDone}>
      <p>Choose a password for {person.email}.</p>
      <input type="hidden" name="email" value={person.email} autoComplete="username" />
      <NewPassword />
    </Form>
  );
}

function NewPassword() {
  return (
    <Field name="password" label="Password" type="password" complete="new-password" help="At least 12 characters." />
  );
}

function Field(props: { name: string; label: string; type?: string; complete: string; help?: string }) {
  return (
    <label>
      <span className="field">{props.label}</span>
      <input
        name={props.name}
        type={props.type ?? "text"}
        autoComplete={props.complete}
        minLength={props.complete === "new-password" ? 12 : undefined}
        required
      />
      {props.help && <span className="note">{props.help}</span>}
    </label>
  );
}

function Form(props: {
  title: string;
  button: string;
  path: string;
  extra?: object;
  onDone: Done;
  children: ReactNode;
}) {
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const given = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setProblem("");
    try {
      const { person } = await ask<{ person: Person }>("POST", props.path, { ...given, ...props.extra });
      props.onDone(person);
    } catch (error) {
      setProblem((error as Error).message);
      setBusy(false);
    }
  };
  return (
    <form onSubmit={(event) => void send(event)}>
      <h1>{props.title}</h1>
      {props.children}
      {problem && <p className="problem" role="alert">{problem}</p>}
      <button className="primary" disabled={busy}>{props.button}</button>
    </form>
  );
}
