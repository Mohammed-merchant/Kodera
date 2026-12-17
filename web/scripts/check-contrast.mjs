// WCAG contrast check of the design tokens in src/app/globals.css, both themes.
// Text must reach 4.5:1 on every surface it is used on. Run: npm run check:contrast
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../src/app/globals.css", import.meta.url), "utf8");

function block(selector) {
  const start = css.indexOf(`${selector} {`);
  const end = css.indexOf("}", start);
  const vars = {};
  for (const m of css.slice(start, end).matchAll(/--([a-z0-9-]+):\s*(#[0-9a-f]{6});/gi)) {
    vars[m[1]] = m[2];
  }
  return vars;
}

function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function ratio(a, b) {
  const [l1, l2] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (l1 + 0.05) / (l2 + 0.05);
}

// [text token, background tokens] pairs the components actually use.
const PAIRS = [
  ["ink", ["bg", "surface", "surface-2", "sunken"]],
  ["ink-2", ["bg", "surface", "surface-2", "sunken"]],
  ["ink-3", ["bg", "surface", "surface-2"]],
  ["accent-ink", ["accent", "accent-hover"]],
  ["accent-text", ["surface", "bg", "accent-soft"]],
  ["ok", ["ok-soft", "surface"]],
  ["warn", ["warn-soft", "surface"]],
  ["err", ["err-soft", "surface"]],
  ["info", ["info-soft", "surface"]],
];

let failed = 0;
for (const [theme, vars] of [["light", block(":root")], ["dark", block(".dark")]]) {
  for (const [fg, bgs] of PAIRS) {
    for (const bg of bgs) {
      const r = ratio(vars[fg], vars[bg]);
      const ok = r >= 4.5;
      if (!ok) failed++;
      console.log(`${ok ? "ok  " : "FAIL"} ${theme.padEnd(5)} ${fg.padEnd(11)} on ${bg.padEnd(12)} ${r.toFixed(2)}:1`);
    }
  }
}
if (failed) {
  console.error(`\n${failed} pair(s) below 4.5:1`);
  process.exit(1);
}
console.log("\nAll text pairs reach 4.5:1.");
