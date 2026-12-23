import { GROUPS } from "@/lib/docs";
import { GITHUB, HOME } from "@/lib/site";

export const dynamic = "force-static";

/** What an AI assistant needs to find its way: https://llmstxt.org */
export function GET() {
  const raw = GITHUB.replace("github.com", "raw.githubusercontent.com");
  const guides = GROUPS.map(({ name, guides }) =>
    [`## ${name}`, "", ...guides.map((guide) => `- [${guide.name}](${raw}/main/${guide.file}): ${guide.about}`)].join("\n"),
  );
  const text = [
    "# ForkOdds",
    "",
    "> Crash tests for AI agents. ForkOdds puts an agent in a pretend copy of a payment, shop or booking system, finds the rare run that ends in disaster (such as a double refund), estimates how often it would happen, and says how to fix it. Python 3.11 or newer: `pip install forkodds`.",
    "",
    `Website: ${HOME}/`,
    "",
    guides.join("\n\n"),
    "",
  ];
  return new Response(text.join("\n"), { headers: { "content-type": "text/plain; charset=utf-8" } });
}
