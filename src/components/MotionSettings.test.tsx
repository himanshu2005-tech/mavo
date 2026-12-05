import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { MotionSettings } from "./MotionSettings";

it("exposes motion, pace, typing and reply controls without provider setup", () => {
  const html = renderToStaticMarkup(<MotionSettings />);
  expect(html).toContain('aria-label="Motion settings"');
  expect(html).toContain('aria-label="Interface motion"');
  expect(html).toContain('aria-pressed="true">Subtle</button>');
  expect(html).toContain('aria-pressed="false">Off</button>');
  expect(html).toContain('for="motion-pace"');
  expect(html).toContain("Typing feedback");
  expect(html).toContain("Reveal new replies");
  expect(html).toContain("Always respects Windows reduced motion.");
  expect(html).not.toContain("API key");
});
