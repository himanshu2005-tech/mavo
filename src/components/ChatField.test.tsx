import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ChatField } from "./ChatField";

it("is a hidden decoration that marks when Mavo is thinking", () => {
  expect(renderToStaticMarkup(<ChatField busy={false} />)).toBe('<div class="chat-field" aria-hidden="true"></div>');
  expect(renderToStaticMarkup(<ChatField busy />)).toContain('data-busy="true"');
});
