import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import type { CrewInstance } from "../types";
import { AgentOrbit, Constellation, appsOf } from "./Constellation";

const agent = (id: string, name: string, permissions: string[]) => ({ id, name, permissions, responsibilities: "", status: "active", is_running: true, runtime_state: "idle", trigger_type: "interval" }) as unknown as CrewInstance;

it("reads the apps an agent works with from what it may do, once each", () => {
  expect(appsOf({ permissions: ["google:gmail:read", "google:gmail:send", "action:calendar.create", "model:invoke", "notification:send"] }).map(a => a.name)).toEqual(["Gmail", "Calendar"]);
  expect(appsOf({ permissions: ["device:metrics", "action:windows.clean_temp"] }).map(a => a.name)).toEqual(["This PC"]);
});

it("puts Mavo in the middle with a line to every agent, and its apps around it", () => {
  const html = renderToStaticMarkup(<Constellation crews={[agent("a", "Inbox Watch", ["google:gmail:read"]), agent("b", "Temp Sweep", ["device:metrics"])]} onOpen={() => {}} />);
  expect(html).toContain("cn-core");
  expect(html.match(/class="cn-link"/g)).toHaveLength(2);
  expect(html).toContain("Inbox Watch");
  expect(html).toContain('title="Gmail"');
});

it("shows one agent's own map: Mavo, the agent, then its apps", () => {
  const html = renderToStaticMarkup(<AgentOrbit crew={agent("a", "Inbox Watch", ["google:gmail:read", "google:calendar:read"])} />);
  expect(html).toContain("orbit-mavo");
  expect(html).toContain("Gmail");
  expect(html).toContain("Calendar");
});
