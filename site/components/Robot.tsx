import styles from "./Robot.module.css";

/** The agent from the film: an ink block with two eyes. */
export function Robot({ mood = "calm", size = 96 }: { mood?: "calm" | "worried" | "happy"; size?: number }) {
  return (
    <span className={styles.robot} data-mood={mood} style={{ fontSize: size }} aria-hidden>
      <i />
      <i />
    </span>
  );
}
