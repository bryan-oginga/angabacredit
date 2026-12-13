// Usage: node minify.mjs <in.css> <out.css>
import { readFileSync, writeFileSync } from "node:fs";
import { transform } from "lightningcss";

const [input, output] = process.argv.slice(2);
const { code } = transform({ filename: input, code: readFileSync(input), minify: true });
writeFileSync(output, code);
