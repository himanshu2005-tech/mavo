import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { roomTimeline } from "./CrewAsk";
import { RoomUpdate } from "./RoomUpdates";
import type { PastRun } from "./RunHistory";

const run: PastRun = { id:"run", at:"2026-11-17T08:00:00Z", state:"done", report:"Your morning plan is ready.",error:null,cards:[],calls:1 };

it("puts automatic updates among messages and deduplicates direct run replies by ID", () => {
  const asks = [{id:"ask", question:"Check now",answer:"Ready",pending:false,at:"2026-11-17T08:01:00Z",run_id:"direct"}];
  const entries = roomTimeline(asks, [run,{...run,id:"direct"}]);
  expect(entries.map(e => e.kind)).toEqual(["update","ask"]);
});

it("renders a distinct timestamped update with one quiet footer, no work details", () => {
  const html = renderToStaticMarkup(<RoomUpdate run={run} />);
  expect(html).toContain('aria-label="Agent update"');
  expect(html).toContain("Your morning plan is ready.");
  expect(html).toContain('<time dateTime="2026-11-17T08:00:00Z">');
  expect(html).not.toContain('<details open');
  expect(html).toContain('<span>Agent update</span>');
  expect(html).toContain('lucide-clock3');
  expect(html).not.toContain('Work details');
  expect(html).toContain('class="room-update-foot"');
});
