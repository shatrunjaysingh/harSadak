/**
 * Messages from the server in the officer's language. The server speaks English; every
 * sentence it can send is listed in server-messages.json (made from the backend code by
 * `python -m scripts.export_messages`) and translated in hi-server.ts. A sentence with
 * values in it is a pattern: "{} GB free ({})" in English, "{1} GB खाली ({2})" in Hindi,
 * the numbers saying which value goes where. A value that is itself a message ("3 hours
 * ago") is translated too. Anything not listed comes through in English, unchanged.
 */

import { HI_SERVER } from "@/lib/hi-server";
import MESSAGES from "@/lib/server-messages.json";
import type { Lang } from "@/lib/i18n";

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const PATTERNS = (MESSAGES as string[])
  .filter((m) => m.includes("{}"))
  // Longer patterns first: "{} entries checked, broken at entry {}" before "{} entries checked".
  .sort((a, b) => b.replace(/\{\}/g, "").length - a.replace(/\{\}/g, "").length)
  .map((m) => ({ en: m, re: new RegExp(`^${m.split("{}").map(esc).join("(.+?)")}$`, "s") }));

export function serverText(lang: Lang, text: string, depth = 0): string {
  if (lang !== "hi" || !text) return text;
  const exact = HI_SERVER[text];
  if (exact) return exact;
  if (depth > 2) return text;
  for (const p of PATTERNS) {
    const m = p.re.exec(text);
    const hi = m && HI_SERVER[p.en];
    if (hi) return hi.replace(/\{(\d+)\}/g, (_, i) => serverText(lang, m[Number(i)] ?? "", depth + 1));
  }
  return text;
}
