import { expect, it } from "vitest";
import { whyNoReply } from "./ModelRoles";

it("says no credit plainly, without the service's long link", () => {
  const said = "OpenAI could not complete the request: You have no credits remaining. Add credits to continue using the API at https://platform.openai.com/settings/organization/billing (429)";
  const why = whyNoReply(said, "OpenAI", "gpt-5");
  expect(why.text).toBe("OpenAI has no credits on this account");
  expect(why.detail).not.toContain("http");
  expect(why.detail).not.toContain("model name");  // the name and key were fine
});

it("tells a wrong key and an unknown model apart, and keeps anything else short", () => {
  expect(whyNoReply("OpenAI could not answer: Incorrect API key provided (401)", "OpenAI", "gpt-5").text).toBe("OpenAI didn't accept the key");
  expect(whyNoReply("The model `gpt-9` does not exist (404)", "OpenAI", "gpt-9").text).toBe('OpenAI doesn\'t have "gpt-9"');
  const other = whyNoReply("Something odd happened " + "x".repeat(400) + " see https://example.com/a", "OpenAI", "gpt-5");
  expect(other.text).toBe("It didn't answer");
  expect(other.detail!.length).toBeLessThanOrEqual(220); expect(other.detail).not.toContain("https://");
});
