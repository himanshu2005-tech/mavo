import { expect, it } from "vitest";
import { looksLight } from "./modelSize";

it("notices a lighter model by its name, never blocking it", () => {
  for (const light of ["gpt-5-mini", "claude-haiku-4-5", "gemini-2.5-flash", "qwen2.5:3b", "minimax/minimax-m3.1-flash", "llama-3.1-8b-instruct"]) expect(looksLight(light)).toBe(true);
  for (const big of ["gpt-5", "claude-sonnet-4-5", "gemini-2.5-pro", "qwen2.5:32b", "alibaba/qwen3-coder-30b-a3b", "mixtral:8x7b", "deepseek-r1"]) expect(looksLight(big)).toBe(false);
});
