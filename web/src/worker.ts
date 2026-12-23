import { answer, type Request } from "./tester.ts";

addEventListener("message", (event: MessageEvent<Request>) => {
  answer(event.data, (reply) => postMessage(reply));
});
