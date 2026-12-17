import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ActionLog, isActionLog } from "./ActionLog";

const log = 'windows.clean_temp {"older_than_days": 1, "empty_recycle_bin": false}\n→ deleted 36 files · freed 0.00 GB · skipped 1504 in use\ndevice.read\n→ cpu 17% · memory 81% · drive 92% used · battery 100% charging\n→ alert: storage';

it("shows each action tag that ran with its arguments, and what it returned under it", () => {
  expect(isActionLog(log)).toBe(true);
  expect(isActionLog("Cleared 0.00 GB of temp files.")).toBe(false);
  const html = renderToStaticMarkup(<ActionLog text={log} />);
  // The name in words; the tag only on hover, never field names or settings that are off.
  expect(html).toContain('title="windows.clean_temp"><b>Delete old temp files</b>');
  expect(html).not.toContain("<code>");
  expect(html).toContain('title="older than days">older than 1 day</span>'); // a setting in words, never a bare 1
  expect(html).not.toContain("empty recycle bin");
  expect(html).toContain("deleted 36 files");
  expect(html).toContain('title="device.read"');
  expect(html.match(/action-log-out/g)).toHaveLength(3);
});

it("ends with finish and the agent's answer under it, whatever its shape", () => {
  const report = 'gmail.search {"query": "from:cred"}\n→ 3 emails\nfinish\nTwo need a reply:\n- CRED form\n- YugaYatra resume';
  expect(isActionLog(report)).toBe(true);
  const html = renderToStaticMarkup(<ActionLog text={report} />);
  expect(html).toContain('title="gmail.search"');
  expect(html).toContain("action-log-answer");
  expect(html).toContain("<li>YugaYatra resume</li>"); // the answer as a report, not raw text
  expect(isActionLog("finish\nnothing new")).toBe(true);
});

it("every report view shows an agent's log as its steps, never as prose with a heading", async () => {
  const { Report } = await import("./Report");
  const html = renderToStaticMarkup(<Report compact text={log} />);
  expect(html).toContain('class="action-log"');
  expect(html).not.toContain("<h");
});
