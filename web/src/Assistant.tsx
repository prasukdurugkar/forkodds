import { INSTALL } from "./code.ts";
import { Command } from "./Command.tsx";

const GUIDE = "https://github.com/prasukdurugkar/forkodds/blob/main/docs/MCP.md";

const ASK = `Crash-test my agent with ForkOdds.
If it makes a mistake, fix my code and check it again.`;

/** For people who write their agent together with a coding assistant. */
export function Assistant() {
  return (
    <section className="product" id="assistant">
      <h2>Or let Claude, Codex or Gemini do it</h2>
      <p className="lead">
        Do you build your agent with an AI assistant? Connect ForkOdds to it once. Then your
        assistant sets up the test, runs it, reads the report, and can fix the code and test again.
      </p>
      <ol className="steps-list">
        <li>
          <div>
            <h3>Install it, and tell your assistant</h3>
            <p>
              Use the line for yours. It speaks MCP, the common language for this, so Cursor, VS Code
              and others work too: <a href={GUIDE}>how to connect each of them</a>.
            </p>
          </div>
          <div>
            <Command>{INSTALL}</Command>
            <h4>Claude Code</h4>
            <Command>claude mcp add forkodds -- forkodds mcp</Command>
            <h4>Codex</h4>
            <Command>codex mcp add forkodds -- forkodds mcp</Command>
            <h4>Gemini CLI</h4>
            <Command>gemini mcp add forkodds forkodds mcp</Command>
          </div>
        </li>
        <li>
          <div>
            <h3>Ask it</h3>
            <p>
              Your agent only meets a pretend payment company. All tests of one session together stop
              at $5, or at a limit that you set.
            </p>
          </div>
          <div>
            <Command>{ASK}</Command>
          </div>
        </li>
      </ol>
    </section>
  );
}
