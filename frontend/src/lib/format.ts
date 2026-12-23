export const BAND_BADGE: Record<string, string> = { high: "badge-success", medium: "badge-warning", low: "badge-danger" };
export const STATUS_BADGE: Record<string, string> = {
  needs_plate: "badge-warning",
  ready_for_review: "badge-info",
  more_evidence: "badge-warning",
  challan_issued: "badge-success",
  approved: "badge-success",
  rejected: "badge",
  warning_issued: "badge-success",
  ai_cleared: "badge",
  ai_pending: "badge",
};

type Lang = "en" | "hi";
// Hindi month and day-part names, Western digits (plate and case numbers stay as typed).
const LOCALE: Record<Lang, string> = { en: "en-IN", hi: "hi-IN-u-nu-latn" };
const IST = "Asia/Kolkata";

/** A moment, in IST: "22 Dec, 10:11 am" (English) or "22 दिस॰, 10:11 am" style (Hindi). */
export const when = (iso: string, lang: Lang = "en") =>
  new Date(iso).toLocaleString(LOCALE[lang], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: IST });

/** A day, in IST. */
export const day = (iso: string, lang: Lang = "en", style: "short" | "medium" = "medium") =>
  new Date(iso).toLocaleDateString(LOCALE[lang], style === "short" ? { day: "numeric", month: "numeric", year: "numeric", timeZone: IST }
    : { day: "numeric", month: "short", year: "numeric", timeZone: IST });

/** A time of day, in IST. */
export const clock = (iso: string, lang: Lang = "en") =>
  new Date(iso).toLocaleTimeString(LOCALE[lang], { timeStyle: "short", timeZone: IST });

/** Date and time with seconds, in IST (evidence times). */
export const stamp = (iso: string, lang: Lang = "en") =>
  new Date(iso).toLocaleString(LOCALE[lang], { dateStyle: "medium", timeStyle: "medium", timeZone: IST });
