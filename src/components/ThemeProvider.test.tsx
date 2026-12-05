import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import { afterEach, expect, it, vi } from "vitest";
import { ThemeProvider, useTheme } from "./ThemeProvider";
import { applyStyle, chooseStyle, chooseTheme, resolveTheme, startTheme, storedStyle, storedTheme } from "../lib/theme";

function fakeWindow(saved: Record<string, string> = {}, windowsDark = true) {
  const store = new Map(Object.entries(saved));
  const dataset: Record<string, string> = {};
  vi.stubGlobal("localStorage", { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v), removeItem: (k: string) => store.delete(k) });
  vi.stubGlobal("document", { documentElement: { dataset } });
  vi.stubGlobal("window", { matchMedia: () => ({ matches: windowsDark, addEventListener() {}, removeEventListener() {} }), addEventListener() {}, removeEventListener() {} });
  return { store, dataset };
}
afterEach(() => vi.unstubAllGlobals());

it("starts in the Swiss style, following Windows, and applies both before the first frame", () => {
  const { dataset } = fakeWindow({}, false);
  expect(storedStyle()).toBe("swiss");
  expect(storedTheme()).toBe("auto");
  startTheme();
  expect(dataset).toMatchObject({ theme: "light", style: "swiss" });
});

it("remembers a chosen style and theme, and forgets the defaults", () => {
  const { store, dataset } = fakeWindow();
  chooseStyle("calm");
  expect(store.get("mavo-style")).toBe("calm");
  expect(dataset.style).toBe("calm");
  chooseStyle("swiss");
  expect(store.has("mavo-style")).toBe(false);  // the default is not stored
  chooseTheme("light");
  expect(resolveTheme(storedTheme())).toBe("light");
  applyStyle("calm");
  expect(dataset.style).toBe("calm");
});

it("gives components the theme, what it resolves to, and the style", () => {
  fakeWindow({ "mavo-theme": "dark", "mavo-style": "calm" });
  function Shown() { const t = useTheme(); return <p>{`${t.theme} ${t.resolved} ${t.style}`}</p>; }
  expect(renderToStaticMarkup(<ThemeProvider><Shown /></ThemeProvider>)).toContain("dark dark calm");
});

it("refuses to be used outside the provider", () => {
  fakeWindow();
  function Lost() { useTheme(); return null; }
  expect(() => renderToStaticMarkup(<Lost />)).toThrow("outside ThemeProvider");
});

it("wraps the whole app, and keeps the Swiss look behind the chosen style", () => {
  const main = readFileSync(new URL("../main.tsx", import.meta.url), "utf8");
  expect(main).toContain("<ThemeProvider><MotionProvider>");
  expect(main.indexOf('import "./swiss.css"')).toBeGreaterThan(main.indexOf('import "./finish.css"'));
  const css = readFileSync(new URL("../swiss.css", import.meta.url), "utf8");
  for (const rule of css.split("}").map(r => r.trim()).filter(r => r && !r.startsWith("/*")))
    expect(rule.replace(/\/\*[\s\S]*?\*\//g, "").trim()).toMatch(/^:root\[data-style=swiss\]/);
});
