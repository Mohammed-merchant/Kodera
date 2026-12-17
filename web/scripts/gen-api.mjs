// Regenerates src/lib/api/schema.d.ts from the running FastAPI's OpenAPI document.
// API_ORIGIN defaults to the local dev server. Works the same on Windows and Unix.
import { execFileSync } from "node:child_process";

const origin = process.env.API_ORIGIN ?? "http://127.0.0.1:8000";
execFileSync(
  process.execPath,
  ["node_modules/openapi-typescript/bin/cli.js", `${origin}/api/v1/openapi.json`, "-o", "src/lib/api/schema.d.ts"],
  { stdio: "inherit" },
);
