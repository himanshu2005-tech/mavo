import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { useAppStore } from "../store/app";
import { CritiqueNote } from "./CrewSetupCard";

it("offers Fix it on a design that is not quite right, so the person never has to explain it", () => {
  useAppStore.setState({ conversations: [{ id: "c1", title: "", messages: [] }] as never, activeConversationId: "c1" });
  const fix = { verdict: "fix" as const, covered: [], issues: ["It reads mail it does not need"], revised: true };
  const html = renderToStaticMarkup(<CritiqueNote critique={fix} crewId="crew-1" />);
  expect(html).toContain("Not quite right yet");
  expect(html).toContain(">Fix it</button>");
  const pass = { verdict: "pass" as const, covered: ["Every 5 minutes"], issues: [], revised: false };
  expect(renderToStaticMarkup(<CritiqueNote critique={pass} crewId="crew-1" />)).not.toContain("Fix it");
});

it("lets the person go ahead though the critic disagreed, and shows what it found at once", () => {
  const fix = { verdict: "fix" as const, covered: [], issues: ["It reads mail it does not need"], revised: true };
  const html = renderToStaticMarkup(<CritiqueNote critique={fix} crewId="crew-1" onGoAhead={() => undefined} />);
  expect(html).toContain(">Go ahead anyway</button>");
  expect(html).toContain("It reads mail it does not need");
  const pass = { verdict: "pass" as const, covered: ["Every 5 minutes"], issues: [], revised: false };
  expect(renderToStaticMarkup(<CritiqueNote critique={pass} crewId="crew-1" onGoAhead={() => undefined} />)).not.toContain("Go ahead anyway");
});
