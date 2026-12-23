import type { ReactNode } from "react";
import type { Rules } from "./desk.ts";

interface Props {
  rules: Rules;
  busy: boolean;
  onChange: (rules: Rules) => void;
  onTest: () => void;
}

export function RulesForm({ rules, busy, onChange, onTest }: Props) {
  const set = (change: Partial<Rules>) => onChange({ ...rules, ...change });
  return (
    <form
      className="rules"
      onSubmit={(event) => {
        event.preventDefault();
        onTest();
      }}
    >
      <h2>Set its rules</h2>

      <Choice
        name="timeout"
        title="When the bank doesn't answer"
        value={rules.onTimeout}
        onPick={(onTimeout) => set({ onTimeout })}
        options={[
          ["retry", "Pay again straight away"],
          ["check", "Check once, then pay again"],
          ["wait", "Check three times, then pay again"],
          ["human", "Ask a person"],
        ]}
      />
      <Choice
        name="reference"
        title="When it pays again"
        value={rules.reference}
        onPick={(reference) => set({ reference })}
        disabled={rules.onTimeout === "human"}
        options={[
          ["new", "Send it as a new payment"],
          ["same", "Send it with the same payment reference"],
        ]}
      />
      <Choice
        name="stop"
        title="Hard limit"
        help="After this many unanswered payments, a person takes the rest of the day. The robot can't ignore this one."
        value={rules.stopAfter}
        onPick={(stopAfter) => set({ stopAfter })}
        inline
        options={[
          [null, "None"],
          [3, "3"],
          [2, "2"],
          [1, "1"],
        ]}
      />
      <Choice
        name="ignores"
        title="How often the AI ignores your rules"
        help="No AI obeys every time. When this one slips, it pays at once as a new payment."
        value={rules.ignores}
        onPick={(ignores) => set({ ignores })}
        inline
        options={[
          [0.2, "1 in 5"],
          [0.05, "1 in 20"],
          [0.01, "1 in 100"],
        ]}
      />

      <button type="submit" className="primary" disabled={busy}>
        {busy ? "Testing" : "Test my robot"}
      </button>
    </form>
  );
}

interface ChoiceProps<T> {
  name: string;
  title: string;
  help?: string;
  value: T;
  options: [T, ReactNode][];
  inline?: boolean;
  disabled?: boolean;
  onPick: (value: T) => void;
}

function Choice<const T>({ name, title, help, value, options, inline, disabled, onPick }: ChoiceProps<T>) {
  return (
    <fieldset className={inline ? "inline" : ""} disabled={disabled}>
      <legend>{title}</legend>
      {help && <p className="help">{help}</p>}
      <div className="options">
        {options.map(([option, label]) => (
          <label key={String(option)}>
            <input
              type="radio"
              name={name}
              checked={option === value}
              onChange={() => onPick(option)}
            />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
