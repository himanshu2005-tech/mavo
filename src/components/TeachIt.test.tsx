import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { TeachIt } from "./TeachIt";
import { TestProgress } from "./TestProgress";

it("offers to show a lost agent the way, in three steps, or to just test again", () => {
  const html = renderToStaticMarkup(<TeachIt crewId="c" job="Check airouter.in credits" message="It explored the site for 3 minutes without finding its page." onTestAgain={() => {}} />);
  expect(html).toContain("It couldn&#x27;t find its way");
  expect(html).toContain("without finding its page");
  expect(html).toContain("press Read this page, then keep going");
  expect(html).toContain("Teach it the way");
  expect(html).toContain("Just test again");
});

it("shows a browsing test exploring against its 3 minutes", () => {
  const html = renderToStaticMarkup(<TestProgress run={{ status: "running", message: "", started_at: new Date(Date.now() - 60_000).toISOString(), limit_seconds: 180, explore: true }} />);
  expect(html).toContain("Exploring the site");
  expect(html).toContain("of 3:00");
  expect(html).toContain("show it the way once");
});
