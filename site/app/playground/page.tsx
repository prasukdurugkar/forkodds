import type { Metadata } from "next";
import { Playground } from "@/components/play/Playground";

export const metadata: Metadata = {
  title: "Playground",
  description: "Set the rules of a refund robot, and see how often it would lose money.",
};

export default function PlaygroundPage() {
  return (
    <main id="content">
      <Playground />
    </main>
  );
}
