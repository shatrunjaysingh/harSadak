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
  "src/app/(officer)/admin/page.tsx",
  "src/app/(officer)/admin/tabs.tsx",
  "src/app/(officer)/results/page.tsx",
  "src/app/(officer)/health/page.tsx",
  "src/app/(officer)/patrol/page.tsx",
  "src/app/(officer)/fleet/page.tsx",
  "src/components/JunctionEditor.tsx",
  "src/components/LaneEditor.tsx",
  "src/components/EvidenceFrame.tsx",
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
  // Server health checks (backend/app/services/server_health.py LABELS).
  "Disk space", "Backup", "Restore drill", "Messages to people", "NIC hand-over files", "NIC payment report", "Camera manager", "Audit log",
  // What each role can do (backend/app/core/rbac.py ROLE_LABEL, the part after the colon).
  "sees cases and results", "decides cases and citizen reports", "also the patrol plan and the team list",
  "accounts and cameras, does not decide cases", "also government connections and modules",
  "reads everything and the audit log, changes nothing", "goes on duty with a patrol vehicle or body camera; sees no cases",
  // Modules (backend/app/services/integrations.py FEATURES).
  "Two-step sign-in for every officer",
  "A code from an authenticator app after the password. Officers without it are asked to set it up before they can work. Switch on before real officers use the system.",
  "Citizen reports", "The public page where people send photos and videos. Warnings only.",
  "Random patrol plan", "Daily random posting of mobile cameras for supervisors.",
  "Notices worded by Indicus", "Indicus writes owner messages; without it the standard wording is used.",
  "Forensic check of citizen photos",
  "Indicus Forensic AI looks for signs a photo was edited or AI-made, before an officer acts. No AI model is used, so it costs no model budget.",
  "AI second look at each case",
  "Indicus looks at the blurred, cropped frame: helmets, riders, plate. Advice to the officer only. Helmet candidates it clears never reach the queue.",
  // Outbox message states and delivery.
  "queued", "held", "sent", "failed", "delivered", "read",
  // Study programme of an area.
  "pilot", "control",
  // LaneEditor direction().
  "left to right", "towards the camera (down the picture)", "right to left", "away from the camera (up the picture)",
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
  for (const m of src.matchAll(/const (?:ACTION|FLAG|LEVEL|KIND_NAME|NAMES|ABOUT)\b[^=]*=\s*\{([\s\S]*?)\};/g))
    for (const q of m[1].matchAll(new RegExp(String.raw`:\s*(?:\[[^,\]]*,\s*)?` + lit, "g"))) keys.add(unq(q[1]));
  // Tables of [key, text, ...] or key: [text, text]: every literal that reads as text (has a space or a capital).
  for (const m of src.matchAll(/const (?:RETENTION_LABEL|REWARD_STATUS)\b[^=]*=\s*[[{]([\s\S]*?)\n[\]}];/g))
    for (const q of m[1].matchAll(new RegExp(lit, "g"))) { const v = unq(q[1]); if (/[A-Z ]/.test(v) && !/^badge/.test(v)) keys.add(v); }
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

// Messages from the server (made by backend `python -m scripts.export_messages`), whose
// Hindi is in src/lib/hi-server.ts. Each English {} needs one Hindi {n}: 1..k, each used.
const serverMsgs = JSON.parse(readFileSync(join(root, "src/lib/server-messages.json"), "utf8"));
const hs = readFileSync(join(root, "src/lib/hi-server.ts"), "utf8");
const hiServer = new Map(
  [...hs.matchAll(/^\s*("(?:[^"\\]|\\.)*")\s*:\s*("(?:[^"\\]|\\.)*"),?\s*$/gm)].map((m) => [JSON.parse(m[1]), JSON.parse(m[2])]),
);
const bad = [];
for (const en of serverMsgs) {
  const hi = hiServer.get(en);
  if (!hi) { bad.push(`no Hindi: ${JSON.stringify(en)}`); continue; }
  const k = en.split("{}").length - 1;
  const used = [...hi.matchAll(/\{(\d+)\}/g)].map((m) => Number(m[1]));
  const ok = new Set(used).size === k && used.length === k && used.every((n) => n >= 1 && n <= k);
  if (!ok) bad.push(`values differ (${k} in English, {${used.join("},{")}} in Hindi): ${JSON.stringify(en)}`);
}
if (bad.length) {
  console.log(`${bad.length} server message(s) not right in src/lib/hi-server.ts:`);
  for (const b of bad) console.log("  " + b);
  process.exit(1);
}
const withValues = serverMsgs.filter((m) => m.includes("{}")).length;
console.log(`Hindi: all ${serverMsgs.length} server messages translated (${withValues} with values).`);
