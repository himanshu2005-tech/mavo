import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

const csp = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'";
export default defineConfig(({ command }) => ({
  plugins: [react(), { name: "production-policy", transformIndexHtml: () => command === "build" ? [{ tag: "meta", attrs: { "http-equiv": "Content-Security-Policy", content: csp }, injectTo: "head-prepend" }] : [] }],
  envPrefix: [],
  server: { fs: { allow: [fileURLToPath(new URL(".", import.meta.url))], deny: ["**/.env", "**/.env.*", "**/.git/**", "**/.openai/**", "**/*.{pem,key,pfx,p12}"] } },
  // One HTML file per page, so every address works on a plain static host.
  build: { target: "chrome105", sourcemap: false, rollupOptions: { input: Object.fromEntries(["index", "tour/index", "connections/index", "download/index", "privacy/index"].map(name => [name.replace("/index", ""), fileURLToPath(new URL(`${name}.html`, import.meta.url))])) } },
  preview: { headers: { "X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin", "Permissions-Policy": "camera=(), microphone=(), geolocation=()" } },
}));
