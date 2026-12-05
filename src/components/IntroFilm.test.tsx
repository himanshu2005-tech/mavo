import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { IntroFilm } from "./IntroFilm";

it("opens on the problem, with the thread, the sources and a way to skip", () => {
  const html = renderToStaticMarkup(<IntroFilm onDone={() => undefined} />);
  expect(html).toContain("Your day is scattered across a dozen places.");
  expect(html).toContain("film-line");
  for (const source of ["Mail", "Calendar", "Tasks", "GitHub"]) expect(html).toContain(source);
  expect(html).toContain(">Skip</button>");
});
