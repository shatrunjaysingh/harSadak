export const BAND_BADGE: Record<string, string> = { high: "badge-success", medium: "badge-warning", low: "badge-danger" };
export const STATUS_BADGE: Record<string, string> = {
  needs_plate: "badge-warning",
  ready_for_review: "badge-info",
  more_evidence: "badge-warning",
  challan_issued: "badge-success",
  approved: "badge-success",
  rejected: "badge",
};

export const when = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" });
