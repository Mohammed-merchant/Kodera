// Regenerates src/lib/api/schema.d.ts from the API's OpenAPI document.
//   npm run gen:api                       from the running API (API_ORIGIN, default 127.0.0.1:8000)
//   OPENAPI_FILE=openapi.json npm run gen:api   from a file (no server needed; see README)
import { execFileSync } from "node:child_process";

const source = process.env.OPENAPI_FILE ?? `${process.env.API_ORIGIN ?? "http://127.0.0.1:8000"}/api/v1/openapi.json`;
execFileSync(process.execPath, ["node_modules/openapi-typescript/bin/cli.js", source, "-o", "src/lib/api/schema.d.ts"], {
  stdio: "inherit",
});
