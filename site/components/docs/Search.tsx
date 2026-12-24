"use client";

import { MagnifyingGlassIcon, XIcon } from "@phosphor-icons/react";
import type MiniSearch from "minisearch";
import { useRouter } from "next/navigation";
import { useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import type { Part } from "@/lib/markdown";
import { around, IDEAS, indexOf } from "@/lib/search";
import { file } from "@/lib/site";
import styles from "./Search.module.css";

const OPEN = "opensearch";

export function SearchButton({ wide = false }: { wide?: boolean }) {
  return (
    <button type="button" className={wide ? styles.wide : styles.small} onClick={() => dispatchEvent(new Event(OPEN))}>
      <MagnifyingGlassIcon size={19} aria-hidden />
      <span>Search the docs</span>
      <kbd aria-hidden>Ctrl K</kbd>
    </button>
  );
}

type Index = MiniSearch<Part>;

async function load(): Promise<Index> {
  const reply = await fetch(file("/search.json"));
  if (!reply.ok) throw new Error(`The search index could not be loaded (${reply.status}).`);
  return indexOf((await reply.json()) as Part[]);
}

export function Search() {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const [index, setIndex] = useState<Index | null>(null);
  const [failed, setFailed] = useState(false);
  const [words, setWords] = useState("");
  const [chosen, setChosen] = useState(0);
  const asked = useDeferredValue(words.trim());

  useEffect(() => {
    let loading: Promise<Index> | null = null;
    const open = () => {
      if (dialog.current?.open) return;
      dialog.current?.showModal();
      setFailed(false);
      loading ??= load();
      loading.then(setIndex, () => {
        loading = null;
        setFailed(true);
      });
    };
    const press = (event: KeyboardEvent) => {
      const typing = (event.target as HTMLElement).closest("input, textarea, select, [contenteditable]");
      if ((event.key.toLowerCase() === "k" && (event.ctrlKey || event.metaKey)) || (event.key === "/" && !typing)) {
        event.preventDefault();
        open();
      }
    };
    addEventListener(OPEN, open);
    addEventListener("keydown", press);
    return () => {
      removeEventListener(OPEN, open);
      removeEventListener("keydown", press);
    };
  }, []);

  const results = useMemo(() => (index && asked ? index.search(asked).slice(0, 12) : []), [index, asked]);

  function go(address: string) {
    dialog.current?.close();
    setWords("");
    router.push(address);
  }

  function move(event: React.KeyboardEvent) {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step && results.length) {
      event.preventDefault();
      const next = (chosen + step + results.length) % results.length;
      setChosen(next);
      list.current?.children[next]?.scrollIntoView({ block: "nearest" });
    }
    if (event.key === "Enter" && results[chosen]) {
      event.preventDefault();
      go(results[chosen].address);
    }
  }

  return (
    <dialog
      ref={dialog}
      className={styles.dialog}
      aria-label="Search the docs"
      onClick={(event) => event.target === dialog.current && dialog.current.close()}
    >
      <div className={styles.box}>
        <label className={styles.field}>
          <MagnifyingGlassIcon size={22} aria-hidden />
          <span className="hidden">Search the docs</span>
          <input
            type="search"
            autoFocus
            autoComplete="off"
            placeholder="Search the docs"
            value={words}
            role="combobox"
            aria-expanded={results.length > 0}
            aria-controls="search-results"
            aria-activedescendant={results[chosen] ? `result-${chosen}` : undefined}
            onChange={(event) => {
              setWords(event.target.value);
              setChosen(0);
            }}
            onKeyDown={move}
          />
          <button type="button" aria-label="Close the search" onClick={() => dialog.current?.close()}>
            <XIcon size={20} aria-hidden />
          </button>
        </label>
        {failed && !index && (
          <p className={styles.note} role="alert">
            The search could not be loaded. Check your connection, then close this and open it again.
          </p>
        )}
        {asked && !index && !failed && (
          <p className={styles.note} role="status">
            Loading the guides
          </p>
        )}
        {asked && index && !results.length && (
          <p className={styles.note} role="status">
            Nothing found for “{asked}”. Try one shorter word.
          </p>
        )}
        {!asked && !failed && (
          <div className={styles.ideas}>
            <p>Type a word, a setting, or part of a message that you saw. Or try one of these:</p>
            {IDEAS.map((idea) => (
              <button
                key={idea}
                type="button"
                onClick={() => {
                  setWords(idea);
                  setChosen(0);
                }}
              >
                {idea}
              </button>
            ))}
          </div>
        )}
        <ul ref={list} id="search-results" role="listbox" aria-label="Results" className={styles.results}>
          {results.map((result, place) => (
            <li
              key={result.id as string}
              id={`result-${place}`}
              role="option"
              aria-selected={place === chosen}
              onMouseMove={() => setChosen(place)}
              onClick={() => go(result.address as string)}
            >
              <b>{result.heading || result.guide}</b>
              {result.heading && <span>{result.guide}</span>}
              <p>{around({ text: result.text, terms: result.terms })}</p>
            </li>
          ))}
        </ul>
      </div>
    </dialog>
  );
}
