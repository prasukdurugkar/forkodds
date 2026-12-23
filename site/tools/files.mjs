// Copies what the site shows from the rest of the repository, so that nothing is kept twice.
import { cpSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";

const from = new URL("../../", import.meta.url);
const to = new URL("../public/", import.meta.url);

for (const folder of ["pictures/", "examples/"]) {
  rmSync(new URL(folder, to), { recursive: true, force: true });
  mkdirSync(new URL(folder, to), { recursive: true });
}
for (const name of readdirSync(new URL("docs/", from))) {
  if (/\.(png|jpg|svg)$/.test(name)) cpSync(new URL(`docs/${name}`, from), new URL(`pictures/${name}`, to));
}
cpSync(new URL("web/public/examples/", from), new URL("examples/", to), { recursive: true });

// The licences of everything that ends up in the visitor's browser.
const SHIPPED = [
  "@fontsource-variable/archivo",
  "@fontsource-variable/jetbrains-mono",
  "@phosphor-icons/react",
  "minisearch",
  "motion",
  "next",
  "react",
  "react-dom",
  "simple-icons",
];
const modules = new URL("../node_modules/", import.meta.url);
const licences = SHIPPED.map((name) => {
  const folder = new URL(`${name}/`, modules);
  const found = readdirSync(folder).find((file) => /^licen[cs]e/i.test(file));
  if (!found) throw new Error(`${name} has no licence file.`);
  return `=== ${name} ===\n\n${readFileSync(new URL(found, folder), "utf8").trim()}\n`;
});
writeFileSync(
  new URL("licenses.txt", to),
  `This website contains these works, under their own licences.\n\n${licences.join("\n")}`,
);
