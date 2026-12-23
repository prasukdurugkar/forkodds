"use client";

import { CheckIcon, CopyIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

/** Copies `text`, or the code in the same frame when there is no text. */
export function Copy({ text, className, children }: { text?: string | (() => string); className?: string; children?: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");

  useEffect(() => {
    if (state === "idle") return;
    const timer = setTimeout(() => setState("idle"), 1800);
    return () => clearTimeout(timer);
  }, [state]);

  async function copy(event: React.MouseEvent<HTMLButtonElement>) {
    const code = event.currentTarget.closest("[data-code]")?.querySelector("pre")?.innerText ?? "";
    try {
      await navigator.clipboard.writeText(typeof text === "function" ? text() : (text ?? code.trimEnd()));
      setState("copied");
    } catch {
      setState("failed");
    }
  }

  const said = { idle: children ?? "Copy", copied: "Copied", failed: "Select it by hand" }[state];
  return (
    <button type="button" className={className} onClick={copy}>
      {state === "copied" ? <CheckIcon size={17} aria-hidden /> : <CopyIcon size={17} aria-hidden />}
      <span aria-live="polite">{said}</span>
    </button>
  );
}
