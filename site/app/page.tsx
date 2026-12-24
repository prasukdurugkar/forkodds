import { Assistants } from "@/components/home/Assistants";
import { End } from "@/components/home/End";
import { Fix } from "@/components/home/Fix";
import { Guard } from "@/components/home/Guard";
import { Hero } from "@/components/home/Hero";
import { Miss } from "@/components/home/Miss";
import { Report } from "@/components/home/Report";
import { Scan } from "@/components/home/Scan";
import { Setup } from "@/components/home/Setup";
import { Steps } from "@/components/home/Steps";
import { Story } from "@/components/home/Story";

export default function Home() {
  return (
    <main id="content">
      <Hero />
      <Story />
      <Miss />
      <Steps />
      <Scan />
      <Setup />
      <Fix />
      <Assistants />
      <Guard />
      <Report />
      <End />
    </main>
  );
}
