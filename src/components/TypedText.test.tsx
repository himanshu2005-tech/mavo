import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ReplyInk, TypedText } from "./TypedText";

it("a reply already there shows whole; a new one starts typing, readable in full to a screen reader", () => {
  const finished = renderToStaticMarkup(<TypedText text="I've drafted an inbox watcher." animate={false} />);
  expect(finished).toContain('data-loading="false"');
  expect(finished).toContain("I&#x27;ve drafted an inbox watcher.");
  expect(finished).not.toContain('class="type-caret"');
  const typing = renderToStaticMarkup(<TypedText text="I've drafted an inbox watcher." animate />);
  expect(typing).toContain('class="type-caret"');
  expect(typing).toContain('<span class="sr-only">I&#x27;ve drafted an inbox watcher.</span>');
});

it("uses the same explicit loading treatment for a real stream", () => {
  const html = renderToStaticMarkup(<ReplyInk loading>Working on your setup…</ReplyInk>);
  expect(html).toContain('data-loading="true"');
  expect(html).toContain('aria-busy="true"');
  expect(html).toContain('class="reply-words"');
  expect(html).toContain('class="type-caret"');
});
