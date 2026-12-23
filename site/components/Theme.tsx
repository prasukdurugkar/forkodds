"use client";

import { MoonIcon, SunIcon } from "@phosphor-icons/react";

/** Runs before the page is drawn, so that it never flashes in the wrong colours. */
export const THEME_SCRIPT = `(()=>{let t;try{t=localStorage.getItem("theme")}catch{}
if(t!=="light"&&t!=="dark")t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";
document.documentElement.dataset.theme=t})()`;

export function ThemeButton({ className }: { className?: string }) {
  function change() {
    const root = document.documentElement;
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    const apply = () => {
      root.dataset.theme = next;
      dispatchEvent(new Event("themechange"));
    };
    try {
      localStorage.setItem("theme", next);
    } catch {
      // Private windows may refuse. The colours still change for this visit.
    }
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (document.startViewTransition && !still) document.startViewTransition(apply);
    else apply();
  }

  return (
    <button type="button" className={className} onClick={change} aria-label="Change between light and dark">
      <SunIcon size={20} data-for="dark" aria-hidden />
      <MoonIcon size={20} data-for="light" aria-hidden />
    </button>
  );
}
