// Lists English strings on the officer screens that have no Hindi in src/lib/hi.ts.
// Keys are the literal first argument of t(...) / tr(...), plus the label maps and
// tab/heading lists those screens pass to t(). Exit 1 if any is missing.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
export const FILES = [
  "src/components/OfficerShell.tsx",
  "src/app/login/page.tsx",
  "src/app/(officer)/cases/page.tsx",
  "src/app/(officer)/cases/[id]/page.tsx",
  "src/app/(officer)/reports/page.tsx",
  "src/app/(officer)/reports/[id]/page.tsx",
  "src/app/(officer)/appeals/page.tsx",
  "src/app/(officer)/duty/page.tsx",
  "src/app/(officer)/account/page.tsx",
];
// Maps in api.ts whose values these screens translate.
const MAPS = ["VIOLATION_LABEL", "STATUS_LABEL", "ROLE_NAME", "REPORT_STATUS"];
// Values that arrive from the server and are translated on screen.
const SERVER = [
  "high", "medium", "low",
  "No violation visible", "Number plate cannot be read", "Plate does not match the registered vehicle",
  "Duplicate of another case", "Exempt vehicle or person (e.g. emergency vehicle)", "Evidence too poor to support a challan",
  "Other (explain)", "Too long ago to act on", "Already reported", "Photo or video too unclear", "Photo looks edited or AI-made",
  "Other", "This is not my vehicle (wrong plate read, or a fake plate)", "I had sold the vehicle before that date",
  "The vehicle was stolen at the time", "There was no violation", "Emergency (medical or similar)",
  "Morning", "Midday", "Afternoon", "Evening", "Night",
];

const unq = (q) => q.slice(1, -1).replace(/\\(["'`\\])/g, "$1");

/** String literals in the first argument of each t(...) / tr(...) call, at any depth, except those compared with ===/!== (conditions). */
function callKeys(src) {
  const out = [];
  const re = /\bt[r]?\(/g;
  let m;
  while ((m = re.exec(src))) {
    let i = m.index + m[0].length, depth = 1, first = true;
    while (i < src.length && depth > 0) {
      const ch = src[i];
      if (ch === '"' || ch === "'" || ch === "`") {
        let j = i + 1;
        while (j < src.length && src[j] !== ch) j += src[j] === "\\" ? 2 : 1;
        const before = src.slice(Math.max(0, i - 5), i), after = src.slice(j + 1, j + 6);
        const compared = /[=!]==\s*$/.test(before) || /^\s*[=!]==/.test(after);
        const lit = src.slice(i, j + 1);
        if (first && !compared && !(ch === "`" && lit.includes("${"))) out.push(unq(lit));
        i = j + 1;
        continue;
      }
      if (ch === "," && depth === 1) first = false; // the second argument holds values, not text
      if (ch === "(" || ch === "{" || ch === "[") depth++;
      else if (ch === ")" || ch === "}" || ch === "]") depth--;
      i++;
    }
  }
  return out;
}

const keys = new Set(SERVER);
const lit = String.raw`("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|` + "`(?:[^`\\\\$]|\\\\.)*`)";
for (const f of FILES) {
  const src = readFileSync(join(root, f), "utf8");
  for (const k of callKeys(src)) keys.add(k);
  for (const m of src.matchAll(new RegExp(String.raw`label:\s*` + lit, "g"))) keys.add(unq(m[1]));
  for (const m of src.matchAll(/\{\[([^\]]*)\]\.map\(\(h\)/g))
    for (const q of m[1].matchAll(new RegExp(lit, "g"))) keys.add(unq(q[1]));
  for (const m of src.matchAll(/const (?:ACTION|FLAG|LEVEL)\b[^=]*=\s*\{([\s\S]*?)\};/g))
    for (const q of m[1].matchAll(new RegExp(String.raw`:\s*(?:\[[^,\]]*,\s*)?` + lit, "g"))) keys.add(unq(q[1]));
}
const api = readFileSync(join(root, "src/lib/api.ts"), "utf8");
for (const name of MAPS) {
  const body = api.match(new RegExp(`export const ${name}[^=]*=\\s*\\{([\\s\\S]*?)\\n\\};`))?.[1] ?? "";
  for (const q of body.matchAll(new RegExp(String.raw`:\s*` + lit, "g"))) keys.add(unq(q[1]));
}
const hi = readFileSync(join(root, "src/lib/hi.ts"), "utf8");
const have = new Set([...hi.matchAll(new RegExp(String.raw`^\s*` + lit + String.raw`\s*:`, "gm"))].map((m) => unq(m[1])));
const missing = [...keys].filter((k) => k.trim() && !/^[\s·…—\-?:.,0-9]*$/.test(k) && !have.has(k)).sort();
if (process.argv.includes("--list")) { for (const k of [...keys].sort()) console.log(JSON.stringify(k)); process.exit(0); }
if (missing.length) {
  console.log(`${missing.length} string(s) on the officer screens have no Hindi in src/lib/hi.ts:`);
  for (const k of missing) console.log("  " + JSON.stringify(k));
  process.exit(1);
}
console.log(`Hindi: all ${keys.size} officer-screen strings translated.`);
