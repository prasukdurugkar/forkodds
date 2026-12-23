import { GUIDES } from "@/lib/docs";
import { parts } from "@/lib/markdown";

export const dynamic = "force-static";

export function GET() {
  return Response.json(GUIDES.flatMap(parts));
}
