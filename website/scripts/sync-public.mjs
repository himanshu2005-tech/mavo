// Exact allowlist: never copy publisher settings, .env, accounts, or workspace data.
import { copyFile, mkdir, access } from "node:fs/promises";
import { fileURLToPath } from "node:url";
const target = new URL("../src/content/privacy.md", import.meta.url);
try {
  await access(new URL("../../PRIVACY.md", import.meta.url));
  await mkdir(new URL("../src/content/", import.meta.url), { recursive: true });
  await copyFile(new URL("../../PRIVACY.md", import.meta.url), target);
  console.log("Synchronized the public privacy notice only.");
} catch (error) {
  if (error.code !== "ENOENT") throw error;
  await access(fileURLToPath(target)); // Standalone Sites checkout uses its reviewed snapshot.
}
await copyFile(target, new URL("../public/privacy.md", import.meta.url));
