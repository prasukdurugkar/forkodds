import "@fontsource-variable/archivo/wdth.css";
import "../styles.css";
import "./team.css";
import { Component, StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { Team } from "./Team.tsx";

/** Shows a way out when a page can't be drawn, instead of an empty window. */
class Safe extends Component<{ children: ReactNode }, { broken: boolean }> {
  override state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  override render() {
    if (!this.state.broken) return this.props.children;
    return (
      <main className="page">
        <h1>This page can't be shown</h1>
        <p>
          Something in it could not be read. <a href="/" onClick={() => location.assign("/")}>Start again</a>, and
          tell whoever runs this dashboard if it keeps happening.
        </p>
      </main>
    );
  }
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Safe>
      <Team />
    </Safe>
  </StrictMode>,
);
