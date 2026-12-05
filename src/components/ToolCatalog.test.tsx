import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { matchingTags, ToolTagList } from "./ToolCatalog";
import type { ToolTag } from "../types";

const tags: ToolTag[] = [
  { id: "find_free_times", label: "Find free calendar time", kind: "code", description: "Checks working days and busy events.", uses_model: false, available: false, blocked: "Connect Calendar and grant read access." },
  { id: "summarise", label: "Summarise", kind: "think", description: "Write a summary.", uses_model: true, available: true, blocked: null },
];

it("distinguishes code from AI without fabricating permission switches or free inference", () => {
  const html = renderToStaticMarkup(<ToolTagList tags={tags} />);
  expect(html).toContain("Built-in helpers");
  expect(html).toContain("Code · 0 AI calls");
  expect(html).toContain("Uses AI");
  expect(html).toContain("Connect Calendar and grant read access.");
  expect(html).not.toContain('role="switch"');
});

it("finds tools by name, tag and description", () => {
  for (const query of ["CALENDAR", "find_free_times", "working days"]) expect(matchingTags(tags, query)).toEqual([tags[0]]);
  expect(renderToStaticMarkup(<ToolTagList tags={tags} query="not-installed" />)).toContain("No matching tools.");
});

it("shows searchable lookup filters and precise access without granting it", () => {
  const lookup: ToolTag = {id:'gmail.search',label:'Search email',kind:'read',description:'Search authorized messages.',uses_model:false,available:false,blocked:'Needs email contents access.',parameters:['on','from_day','to_day','from_address'],required_capabilities:['google:gmail:body']};
  expect(matchingTags([lookup], 'from_day')).toEqual([lookup]);
  const html = renderToStaticMarkup(<ToolTagList tags={[lookup]} />);
  for (const text of ['Filters &amp; fields','from_day','to_day','Required access','google:gmail:body','Needs setup']) expect(html).toContain(text);
  expect(html).not.toContain('role="switch"');
});

it('shows result contracts and safe retry behavior without inventing a grant', () => {
  const action: ToolTag = { id:'calendar.create', label:'Create event', kind:'action',
    description:'Add a calendar event.', uses_model:false, available:true, blocked:null,
    result_contract:'Read back the event ID and its approved times. No invitation was sent.',
    retry_policy:'reconcile_before_retry', required_capabilities:['google:calendar:write'] };
  const html = renderToStaticMarkup(<ToolTagList tags={[action]} />);
  expect(html).toContain('Success means');
  expect(html).toContain('No invitation was sent.');
  expect(html).toContain('Uncertain changes are not automatically retried.');
  expect(matchingTags([action], 'invitation')).toEqual([action]);
  expect(html).not.toContain('role="switch"');
});

it('keeps mandatory file/script confirmation clear', () => {
  const action: ToolTag = { id:'files.delete', label:'Delete file', kind:'action',
    description:'Recycle files.', uses_model:false, available:true, blocked:null,
    approval_policy:'always' };
  expect(renderToStaticMarkup(<ToolTagList tags={[action]} />)).toContain('always needs your confirmation');
});
