// Usage (from the repo root): node scripts/build_public_assets/purge.mjs <in.css> <out.css>
// Uses the PurgeCSS API rather than its CLI, whose config loader fails on Windows paths.
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { PurgeCSS } from "purgecss";

const require = createRequire(import.meta.url);
const config = require("./purgecss.config.cjs");
const [input, output] = process.argv.slice(2);

const [result] = await new PurgeCSS().purge({
  ...config,
  css: [{ raw: readFileSync(input, "utf8") }],
});
writeFileSync(output, result.css);
