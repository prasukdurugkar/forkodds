/** The mark: a line that runs straight on, and one that leaves it. */
export function Mark({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="var(--logo)" strokeWidth="2.1" aria-hidden>
      <path d="M1.5 13H6L12 3" />
      <path d="M6 13h8.5" />
    </svg>
  );
}
