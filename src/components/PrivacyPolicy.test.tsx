import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import policy from "../../PRIVACY.md?raw";
import { PrivacyPolicyCard, PrivacyPolicyContent, PrivacyPolicyLink } from "./PrivacyPolicy";

it("renders the full bundled policy, including retention, providers and deletion limits", () => {
  const html = renderToStaticMarkup(<PrivacyPolicyContent />);
  for (const text of ["Mavo Privacy Policy", "What stays on your computer", "What can leave your computer", "Google Workspace information and limited use", "Your choices, revocation and deletion", "Contact and updates", "Reading this policy is not a resource grant"]) expect(html).toContain(text);
  expect(policy).toContain("not an encrypted vault");
  expect(policy).toContain("Privacy and deletion requests: hello.mavodev@gmail.com");
  expect(html).toContain("hello.mavodev@gmail.com");
  expect(policy).not.toContain("email has not yet been configured");
  expect(html).not.toContain("Show more");
});

it("offers a policy reader without granting permissions or requiring a session", () => {
  const html = renderToStaticMarkup(<PrivacyPolicyLink />);
  expect(html).toContain('type="button"');
  expect(html).toContain("Privacy policy");
  expect(html).not.toContain("Sign in");
  expect(html).not.toContain('role="switch"');
  expect(renderToStaticMarkup(<PrivacyPolicyCard />)).toContain('aria-label="Privacy"');
});
