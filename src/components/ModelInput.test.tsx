import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ModelInput } from "./ModelInput";

it("retains a real required input and allows provider model IDs outside suggestions",()=>{
  const html=renderToStaticMarkup(<ModelInput name="model" required aria-label="Model" value="my/private-model" options={["local-model","cloud-model"]} onValueChange={()=>{}} />);
  expect(html).toContain('role="combobox"');expect(html).toContain('name="model"');expect(html).toContain('required=""');
  expect(html).toContain('value="my/private-model"');expect(html).not.toContain('<datalist');expect(html).not.toContain('role="listbox"');
  expect(html).toContain('>Models</button>');expect(html).not.toContain('<svg');
});
it("preserves disabled and readonly controls without exposing an active picker",()=>{
  const html=renderToStaticMarkup(<ModelInput disabled readOnly value="fixed" options={["fixed"]} onValueChange={()=>{}} />);
  expect(html).toMatch(/readonly=""/i);expect(html).toContain('disabled=""');expect(html).toContain('aria-expanded="false"');
});
it("escapes model values rather than inserting provider-provided HTML",()=>{
  const html=renderToStaticMarkup(<ModelInput value={'<script>alert("x")</script>'} options={[]} onValueChange={()=>{}} />);
  expect(html).not.toContain('<script>');expect(html).toContain('&lt;script&gt;');expect(html).not.toContain('Choose a model');
});
