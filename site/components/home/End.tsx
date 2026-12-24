import Link from "next/link";
import { Fork, Rise, Wipe } from "../Field";
import { Lines } from "../Lines";
import styles from "./End.module.css";

export function End() {
  return (
    <>
      <Wipe />
      <section className={`sun ${styles.end}`}>
        <Fork />
        <div className={`wrap section ${styles.row}`}>
          <h2>
            <Rise>Find the bad day before your customers do</Rise>
          </h2>
          <div>
            <Lines lines={["pip install forkodds", "forkodds test refunds --ai pretend"]} />
            <p>This test is free, needs no account, and takes 10 to 20 seconds.</p>
            <Link className="button" href="/docs/quickstart/">
              Run a free test
            </Link>
          </div>
        </div>
      </section>
    </>
  );
}
