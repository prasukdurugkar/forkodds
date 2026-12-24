"use client";

import { GithubLogoIcon, ListIcon, XIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { GITHUB } from "@/lib/site";
import styles from "./Header.module.css";
import { Mark } from "./Mark";
import { SearchButton } from "./docs/Search";
import { ThemeButton } from "./Theme";

const PAGES = [
  { href: "/playground/", name: "Playground" },
  { href: "/evidence/", name: "Evidence" },
  { href: "/docs/", name: "Docs" },
];

export function Header() {
  const path = usePathname();
  const menu = useRef<HTMLDialogElement>(null);

  useEffect(() => menu.current?.close(), [path]);

  const links = PAGES.map(({ href, name }) => (
    <Link
      key={href}
      href={href}
      aria-current={path.startsWith(href) ? "page" : undefined}
      onClick={() => menu.current?.close()}
    >
      {name}
    </Link>
  ));

  return (
    <header className={styles.header}>
      <div className={`wrap ${styles.row}`}>
        <Link href="/" className={styles.name}>
          <Mark />
          ForkOdds
        </Link>
        <nav className={styles.pages} aria-label="Main">
          {links}
        </nav>
        <div className={styles.tools}>
          <SearchButton />
          <a className={`${styles.icon} ${styles.github}`} href={GITHUB} aria-label="ForkOdds on GitHub">
            <GithubLogoIcon size={21} aria-hidden />
          </a>
          <ThemeButton className={styles.icon} />
          <button
            type="button"
            className={`${styles.icon} ${styles.open}`}
            aria-label="Open the menu"
            onClick={() => menu.current?.showModal()}
          >
            <ListIcon size={23} aria-hidden />
          </button>
        </div>
      </div>
      <dialog
        ref={menu}
        className={styles.menu}
        aria-label="Menu"
        onClick={(event) => event.target === menu.current && menu.current.close()}
      >
        <button type="button" className={styles.icon} aria-label="Close the menu" onClick={() => menu.current?.close()}>
          <XIcon size={23} aria-hidden />
        </button>
        <nav aria-label="Main, small screens">{links}</nav>
      </dialog>
    </header>
  );
}
