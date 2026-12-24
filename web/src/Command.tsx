import { useRef, useState } from "react";

/** Something to paste into a terminal or a file. */
export function Command({ children }: { children: string }) {
  const [says, setSays] = useState("Copy");
  const text = useRef<HTMLElement>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(children);
      setSays("Copied");
    } catch {
      // Browsers only let a page copy over https or on this computer. So select it for the keyboard.
      getSelection()?.selectAllChildren(text.current!);
      setSays("Selected: now copy it with your keyboard");
    }
    setTimeout(() => setSays("Copy"), 4000);
  };
  return (
    <div className="command">
      <pre tabIndex={0}>
        <code ref={text}>{children}</code>
      </pre>
      <button type="button" className="small" onClick={copy}>
        <span aria-live="polite">{says}</span>
      </button>
    </div>
  );
}
