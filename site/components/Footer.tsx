import Link from "next/link";
import { file, GITHUB, PYPI } from "@/lib/site";
import styles from "./Footer.module.css";

export function Footer() {
  return (
    <footer className={styles.footer}>
      <div className={`wrap ${styles.row}`}>
        <p className={styles.about}>
          ForkOdds is free and open source, under the Apache 2.0 licence. Stripe, Razorpay, Shopify, WooCommerce and
          Cal.com are names of their owners. None of them made or checked it.
        </p>
        <nav aria-label="More">
          <Link href="/docs/quickstart/">Quickstart</Link>
          <Link href="/docs/">All guides</Link>
          <Link href="/docs/changes/">What changed</Link>
          <Link href="/playground/">Playground</Link>
          <Link href="/evidence/">Evidence</Link>
          <a href={GITHUB}>GitHub</a>
          <a href={PYPI}>PyPI</a>
          <a href={`${GITHUB}/issues`}>Report a problem</a>
          <a href={file("/licenses.txt")}>Licences</a>
        </nav>
      </div>
    </footer>
  );
}
