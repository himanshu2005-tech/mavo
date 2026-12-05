import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
import { AlertVoice } from "./AlertVoice";

it("puts a read-aloud button and voice options on an alert", () => {
  const html = renderToStaticMarkup(<AlertVoice text="Rahul replied." />);
  expect(html).toContain('aria-label="Read aloud"');
  expect(html).toContain('aria-label="Voice options"');
  expect(html).not.toContain("Loudness");  // folded until opened
});
