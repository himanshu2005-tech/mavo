import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ command, mode }) => {
  const exposed = loadEnv(mode, process.cwd(), "VITE_");
  const secrets = Object.keys(exposed).filter(key => /key|token|secret|password|credential/i.test(key));
  if (command === "build" && secrets.length) throw new Error(`Remove secret-bearing VITE variables before building: ${secrets.join(", ")}. Desktop credentials belong in native IPC, not the bundle.`);
  return {
  plugins: [react()],
  clearScreen: false,
  server: {
    port: 1420,
    strictPort: true,
    watch: { ignored: ["**/.build/**", "**/backend/**", "**/src-tauri/**"] },
    fs: { deny: ["**/.env", "**/.env.*", "**/*.{crt,pem,key,pfx,p12,dpapi,db,sqlite,sqlite3}", "**/.git/**", "**/.openai/**", "**/.build/**", "**/backend/**", "**/publisher/**", "**/.venv/**"] }
  },
  envPrefix: ["VITE_", "TAURI_ENV_"],
  build: { target: "chrome105", minify: "oxc", sourcemap: false }
  };
});
