export const BASE = process.env.NEXT_PUBLIC_BASE_PATH ?? "";
export const HOME = "https://prasukdurugkar.github.io/forkodds";
export const GITHUB = "https://github.com/prasukdurugkar/forkodds";
export const PYPI = "https://pypi.org/project/forkodds/";

/** The address of a file in `public`, which Next.js doesn't put below the base path by itself. */
export const file = (path: string) => `${BASE}${path}`;
