import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { MailCard, letterOf, mailState } from "./MailCard";
import { ThoughtCard } from "./ThoughtCard";
import { waitingOf } from "./WaitingChanges";
import type { ActionRequest } from "../types";

const send = (over: Partial<ActionRequest> = {}): ActionRequest => ({
  id: "a1", crew_id: "c1", crew_name: "Mail helper", source: "crew", operation: "gmail.send", status: "pending",
  arguments: { to: "me@example.com", subject: "Re: Lunch on Friday", body: "Hi,\n\nFriday works for me.\n\nThanks", thread_id: "t1" },
  result: null, error: null, created_at: "2026-12-02T10:00:00Z", finished_at: null, ...over,
});

it("reads an email action as a letter, and nothing else as one", () => {
  expect(letterOf("gmail.send", send().arguments)).toMatchObject({ to: "me@example.com", subject: "Re: Lunch on Friday", reply: true });
  expect(letterOf("calendar.create", { summary: "x" })).toBeNull();
  expect(mailState("completed")).toBe("sent");
  expect(mailState("rejected")).toBe("declined");
});

it("shows an email waiting for an OK as a letter, not a line of text", () => {
  const [item] = waitingOf([], [send()], () => true);
  expect(item.mail?.to).toBe("me@example.com");
  const html = renderToStaticMarkup(<MailCard letter={item.mail!} />);
  expect(html).toContain('data-state="waiting"');
  expect(html).toContain("Re: Lunch on Friday");
  expect(html).toContain("me@example.com");
  expect(html).toContain("Friday works for me.");
  expect(html).toContain("Waiting for your OK");
  expect(html).not.toContain("gmail");
});

it("draws a sent email in a run's steps as a small letter", () => {
  const html = renderToStaticMarkup(<ThoughtCard thought={{ label: "", text: "", tool: "gmail.send", about: "Weekly summary", outcome: "done" }} />);
  expect(html).toContain('class="mail-card"');
  expect(html).toContain('data-compact="true"');
  expect(html).toContain("Weekly summary");
  expect(html).toContain("Sent");
});
