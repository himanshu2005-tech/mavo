import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { AskAccess } from "./AskAccess";

vi.mock("../lib/useGoogleConnection", () => ({ useGoogleConnection: () => ({ busy: false, error: null, connect: vi.fn() }) }));

const asked = { id: "a", question: "any mail from my professor?", answer: "I'd need to read your Gmail to find that. Allow it?", pending: false, at: "now", kind: "access" as const, needs: ["google:gmail:read"] };

it("asks in plain words, with one Allow button, and says it is only reading", () => {
  const html = renderToStaticMarkup(<AskAccess crewId="c" item={asked} onAnswered={() => undefined} />);
  expect(html).toContain("Allow it?");
  expect(html).toContain("See who emailed you and the subject");
  expect(html).not.toContain("google:gmail:read");
  expect(html).toContain(">Allow</button>");
  expect(html).toContain("Only reading");
});

it("once allowed, shows that instead of the button", () => {
  const html = renderToStaticMarkup(<AskAccess crewId="c" item={{ ...asked, allowed: true }} onAnswered={() => undefined} />);
  expect(html).toContain("Allowed");
  expect(html).not.toContain(">Allow</button>");
});
