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

it("has one look, follows Windows, and applies both before the first frame", () => {
  const { dataset } = fakeWindow({ "mavo-style": "swiss" }, false);
  expect(storedStyle()).toBe("mavo");  // an old Swiss or Calm choice is the one look now
  expect(storedTheme()).toBe("auto");
  startTheme();
  expect(dataset).toMatchObject({ theme: "light", style: "mavo" });
});

it("remembers a chosen theme, and stores no style", () => {
  const { store, dataset } = fakeWindow();
  chooseStyle("mavo");
  expect(store.has("mavo-style")).toBe(false);  // the default is not stored
  chooseTheme("light");
  expect(resolveTheme(storedTheme())).toBe("light");
  applyStyle("mavo");
  expect(dataset.style).toBe("mavo");
});

it("gives components the theme, what it resolves to, and the style", () => {
  fakeWindow({ "mavo-theme": "dark", "mavo-style": "calm" });
  function Shown() { const t = useTheme(); return <p>{`${t.theme} ${t.resolved} ${t.style}`}</p>; }
  expect(renderToStaticMarkup(<ThemeProvider><Shown /></ThemeProvider>)).toContain("dark dark mavo");
});

it("refuses to be used outside the provider", () => {
  fakeWindow();
  function Lost() { useTheme(); return null; }
  expect(() => renderToStaticMarkup(<Lost />)).toThrow("outside ThemeProvider");
});

it("wraps the whole app, and loads the one look after every older stylesheet", () => {
  const main = readFileSync(new URL("../main.tsx", import.meta.url), "utf8");
  expect(main).toContain("<ThemeProvider><MotionProvider>");
  const imports = [...main.matchAll(/import "\.\/([a-z-]+)\.css"/g)].map(m => m[1]);
  expect(imports.slice(-4)).toEqual(["theme", "shell", "bento", "orb"]);  // orb: the desktop icon
  expect(imports).not.toContain("swiss");
});
