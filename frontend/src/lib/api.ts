/**
 * The backend, through the same origin (next.config.mjs rewrites /api).
 * The session lives in an HttpOnly cookie: this code never sees or stores a token,
 * and nothing personal is put in a URL.
 */

import { currentLang } from "@/lib/i18n";
import { serverText } from "@/lib/server-text";
export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    ...init,
    credentials: "same-origin",
    cache: "no-store",
    headers: { ...(init.body ? { "Content-Type": "application/json" } : {}), ...(init.headers ?? {}) },
  });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      message = typeof body.detail === "string" ? serverText(currentLang(), body.detail) : message;
    } catch {}
    if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/") && !path.startsWith("/public/")) {
      window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}${message.includes("without use") ? "&why=idle" : ""}`;
    }
    throw new ApiError(res.status, message);
  }
  return res.json() as Promise<T>;
}

export type Officer = {
  id: string;
  username: string;
  full_name: string;
  designation: string;
  badge_no: string;
  role: string;
  jurisdiction_path: string;
  permissions: string[];
  must_change_password: boolean;
  two_step: boolean;
  two_step_required: boolean;
  must_set_up_two_step: boolean;
  recovery_codes_left: number;
};

export type CaseSummary = {
  id: string;
  number: string;
  violation: string;
  camera_id: string;
  place: string;
  jurisdiction_path: string;
  observed_at: string;
  status: string;
  confidence: number;
  confidence_band: "high" | "medium" | "low";
  plate: string | null;
  detections: number;
};

export type Box = { label: string; box: [number, number, number, number]; score?: number };

type Judged = { decided: number; real: number; wrong: number; challans: number; real_share: number | null };
export type Accuracy = {
  by_violation: (Judged & { violation: string; label: string; challan_share: number | null })[];
  by_camera: (Judged & { camera_id: string; kind: string })[];
  ai: { checked_and_decided: number; agree: number; ai_yes_officer_no: number; ai_no_officer_yes: number;
        ai_unsure: number; cleared: number; cleared_reopened: number };
};

export type TimeSource = {
  status: "ok" | "drift" | "unknown" | "bad";
  problem?: string;
  source?: "receiver" | "camera_file" | "camera_name" | "camera_checked" | null;
  ntp_server?: string | null;
  offset_ms?: number | null;
  checked_at?: string | null;
};

export type CameraHealth = {
  id: string; name: string; place: string; kind: string; mobile: boolean; jurisdiction_path: string;
  state: "ok" | "behind" | "clock" | "gps" | "silent" | "never"; reason: string;
  last_seen_at: string | null; last_frame_at: string | null; backlog_s: number | null; pending_files: number | null;
  clock_offset_ms: number | null; ntp_server: string | null; gps_last_at: string | null; errors: string[];
  software: string | null; silent_since: string | null;
};

export type GpsFix = { at: string; lat: number; lon: number; accuracy_m: number | null; speed_kmh: number | null; heading_deg: number | null };

export type CaseLocation =
  | { status: "uncertain"; problems: string[] }
  | {
      status: "ok";
      lat: number;
      lon: number;
      accuracy_m: number | null;
      source: "camera_survey" | "device_gps";
      device: string;
      surveyed_at?: string;
      gps_at?: string;
      road?: string | null;
      heading_deg?: number | null;
      speed_kmh?: number | null;
      backfilled?: boolean;
    };

/** A lane as fractions of the picture (0–1), and the way traffic may move in it. */
export type Lane = { polygon: [number, number][]; direction: [number, number] };
export type PlateScores = { trust_after: number; trust_share: number; blind_share: number;
  cameras: { camera_id: string; reads: number; checked: number; right: number; share: number | null; trusted: boolean; needed: number }[] };
type MarkCounts = { marks: number; matched: number; missed: number; camera_only: number };
export type MarksScore = {
  days: number; match_seconds: number; total: MarkCounts; caught_share: number | null;
  by_violation: (MarkCounts & { violation: string; label: string; caught_share: number | null })[];
  shifts: (MarkCounts & { shift_id: string; started_at: string; vehicle_id: string | null; bodycam_id: string | null; cameras: number })[];
};
export type CameraRow = {
  id: string;
  name: string;
  place: string;
  kind: string;
  mobile: boolean;
  jurisdiction_path: string;
  device_approval_ref: string | null;
  lat: number | null;
  lon: number | null;
  road: string | null;
  heading_deg: number | null;
  accuracy_m: number | null;
  note: string | null;
  surveyed_at: string | null;
  surveyed_by: string | null;
  location_status: "surveyed" | "not_surveyed" | "per_frame_gps";
  frames: number;
  lanes?: Lane[];
  lanes_at?: string | null;
  zones?: Zones;
  snapshot_at?: string | null;
  snapshot_source?: string | null;
};

export type Workload = {
  zones: { area: string; waiting: Record<string, number>; waiting_total: number; oldest_waiting_hours: number | null;
    decided_7d: number; median_hours_to_decide: number | null; reports_waiting: number; appeals_open: number;
    oldest_appeal_hours: number | null }[];
  officers?: { name: string; badge: string; area: string; decided_7d: number; decided_30d: number; approved: number;
    rejected: number; median_hours_to_decide: number | null; cancelled_on_appeal_90d: number }[];
};
export type RepeatVehicle = {
  plate: string; total: number; challans: number; warnings: number; unpaid: number; disqualifying: number;
  by_offence: Record<string, number>; first: string; last: string;
  cases: { id: string; number: string | null; offence: string; at: string }[];
};

export type Retention = {
  rules: Record<string, number>; minimum: Record<string, number>; default: Record<string, number>;
  due: Record<string, number>;
};

/** A fixed camera's junction markings, as fractions of the picture (0–1). */
export type Zones = {
  stop_line?: { line: [[number, number], [number, number]]; towards: [number, number] };
  signal?: [[number, number], [number, number]];
  no_parking?: [number, number][][];
  no_parking_minutes?: number;
};

export type CaseDetail = Omit<CaseSummary, "detections"> & {
  detections: Detection[];
  camera: { id: string; name: string; place: string; kind: string; device_approval_ref: string | null };
  /** The camera's own plate read: null while its camera is measured and the officer has not typed. */
  plate_read: null | { text: string; confidence: number; crop_evidence_id: string | null; officer?: string; match?: boolean; blind: boolean };
  plate_source: "vision" | "officer" | "ai" | null;
  purged_at?: string | null;
  /** For a body camera or a patrol vehicle's camera: who was on duty with it. */
  recorded_on_duty?: { officer: string; designation: string; badge_no: string; vehicle_id: string | null;
    bodycam_id: string | null; started_at: string; ended_at: string | null } | null;
  offence: { label: string; label_hi: string; section: string; fine_inr: number };
  evidence_hashes: string[];
  location: CaseLocation;
  time_source: TimeSource;
  ai_check: null | {
    status: "done" | "failed" | "unavailable";
    outcome?: "yes" | "no" | "unsure";
    error?: string;
    answer?: {
      two_wheeler: boolean | null;
      riders: number | null;
      riders_without_helmet: number | null;
      wrong_side: boolean | null;
      plate: string;
      plate_readable: boolean;
      violation_seen: string;
      note: string;
    };
  };
  lookup: null | { plate: string; found: boolean; vehicle: Record<string, string> | null; source: string; looked_up_at: string };
  decisions: { decision: string; reason_code: string | null; reason_text: string | null; officer: string; badge_no: string; decided_at: string }[];
  challan: null | { id: string; number: string; demo: boolean; pdf_sha256: string; issued_at: string };
  vehicle_history: null | { earlier_cases: number; challans: number; warnings: number };
  flags: string[];
  history: { seq: number; at: string; action: string; actor_type: string; detail: Record<string, unknown> }[];
};

export type Detection = {
  id: string;
  observed_at: string;
  confidence: number;
  track_id: string;
  boxes: Box[];
  model_versions: Record<string, string>;
  frame: { id: string; sha256: string };
  frame_index: number | null;
  extra: Record<string, unknown>;
};

export type Area = {
  path: string;
  name: string;
  level: "state" | "district" | "zone";
  geo?: { polygons?: number[][][]; points?: number[][]; radius_km?: number; approximate?: boolean } | null;
};

export type Results = {
  cases: number;
  by_status: Record<string, number>;
  by_violation: Record<string, number>;
  reject_reasons: Record<string, number>;
  approval_rate: number | null;
  cancelled_on_appeal: number;
};

export const api = {
  authConfig: () => call<{ product_name: string; demo_mode: boolean; idle_minutes: number }>("/auth/config"),
  login: (username: string, password: string) =>
    call<Officer | { two_step: true }>("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) }),
  twoStep: (code: string) => call<Officer>("/auth/two-step", { method: "POST", body: JSON.stringify({ code }) }),
  twoStepSetup: () => call<{ secret: string; uri: string; qr_svg: string }>("/auth/two-step/setup", { method: "POST" }),
  twoStepEnable: (code: string) =>
    call<{ recovery_codes: string[]; officer: Officer }>("/auth/two-step/enable", { method: "POST", body: JSON.stringify({ code }) }),
  newRecoveryCodes: (code: string) =>
    call<{ recovery_codes: string[] }>("/auth/two-step/recovery-codes", { method: "POST", body: JSON.stringify({ code }) }),
  twoStepDisable: (password: string) => call<Officer>("/auth/two-step/disable", { method: "POST", body: JSON.stringify({ password }) }),
  logout: () => call<{ ok: boolean }>("/auth/logout", { method: "POST" }),
  me: () => call<Officer>("/auth/me"),
  changePassword: (current: string, next: string) =>
    call<Officer>("/auth/password", { method: "POST", body: JSON.stringify({ current, new: next }) }),
  areas: () => call<Area[]>("/jurisdictions"),
  reference: () =>
    call<{ offences: Record<string, { label: string; label_hi: string; section: string; fine_inr: number }>; reject_reasons: Record<string, string> }>(
      "/reference",
    ),
  cases: (params: { status?: string; area?: string }) => {
    const q = new URLSearchParams();
    if (params.status) q.set("status", params.status);
    if (params.area) q.set("area", params.area);
    return call<CaseSummary[]>(`/cases${q.size ? `?${q}` : ""}`);
  },
  case: (id: string) => call<CaseDetail>(`/cases/${id}`),
  reopen: (id: string) => call<{ status: string }>(`/cases/${id}/reopen`, { method: "POST" }),
  setPlate: (id: string, plate: string) =>
    call<{ plate: string; found: boolean; vehicle: Record<string, string> | null; status: string }>(`/cases/${id}/plate`, {
      method: "POST",
      body: JSON.stringify({ plate }),
    }),
  decide: (
    id: string,
    body: { decision: "approve" | "reject" | "more_evidence"; reason_code?: string; reason_text?: string; vehicle_match_confirmed?: boolean; evidence_seen: string[] },
  ) => call<{ status: string; challan: { id: string; number: string } | null }>(`/cases/${id}/decision`, { method: "POST", body: JSON.stringify(body) }),
  results: (area?: string) => call<Results>(`/results${area ? `?area=${encodeURIComponent(area)}` : ""}`),
};

export type ReportSummary = {
  id: string;
  reference: string;
  violation: string;
  place: string;
  jurisdiction_path: string;
  observed_at: string;
  created_at: string;
  status: string;
  media_kind: "photo" | "video";
  plate: string | null;
  frames: number;
};

export type ReportDetail = Omit<ReportSummary, "frames"> & {
  offence: { label: string; label_hi: string };
  frames: { id: string; sha256: string; faces_blurred: number }[];
  original_sha256: string[];
  capture: Capture | null;
  forensics: null | {
    status: "done" | "failed" | "not_checked";
    reason?: "video" | "not_connected";
    level?: "clear" | "low" | "medium" | "high" | "unchecked";
    photos?: { level: string; score: number | null; found: { title: string; severity: string }[] }[];
  };
  vehicle: Record<string, string> | null;
  reason_code: string | null;
  decided_by: string | null;
  decided_at: string | null;
  warning: null | { number: string; text: string; delivery: string };
  reasons: Record<string, string>;
  /** Where the state allows challans from citizen reports: what still stops this one. */
  challan: { turned_on: boolean; problems: string[]; case: { id: string; number: string } | null };
};
export type NicBatch = { id: string; number: string; rows: number; sha256: string; status: "ready" | "uploaded" | "numbered";
  made_at: string; uploaded_at: string | null; numbered: number };
export type CitizenChallanRules = { on: boolean; notification_ref: string; offences: string[]; max_age_days: number };

export type RewardRules = { on: boolean; order_ref: string; amount_inr: number; when: "stood" | "paid"; hold_days: number;
  monthly_cap: number; claim_days: number };
export type RewardSummary = { rules: RewardRules; by_status: Record<string, { count: number; inr: number }>;
  batches: { batch: string; rewards: number; inr: number; paid_at: string | null }[] };
/** What a reporter sees about their reward. */
export type ReporterReward = { status: "earned" | "claimed" | "in_batch" | "paid" | "void" | "lapsed"; amount_inr: number;
  claim_by: string | null; paid_at: string | null };

export type PatrolPlan = {
  day: string;
  area: string;
  sites: number;
  plan: { team: number; shift: string; window: string; stay_minutes: number; site: string; area: string; note: string }[];
};

export const reportsApi = {
  list: (params: { status?: string; area?: string }) => {
    const q = new URLSearchParams();
    if (params.status) q.set("status", params.status);
    if (params.area) q.set("area", params.area);
    return call<ReportSummary[]>(`/reports${q.size ? `?${q}` : ""}`);
  },
  get: (id: string) => call<ReportDetail>(`/reports/${id}`),
  plate: (id: string, plate: string) =>
    call<{ plate: string; found: boolean; vehicle: Record<string, string> | null }>(`/reports/${id}/plate`, {
      method: "POST",
      body: JSON.stringify({ plate }),
    }),
  decide: (id: string, decision: "warn" | "challan" | "not_actionable", reason_code?: string) =>
    call<{ status: string; warning: string | null }>(`/reports/${id}/decision`, {
      method: "POST",
      body: JSON.stringify({ decision, reason_code }),
    }),
  frameUrl: (id: string, frameId: string) => `/api/v1/reports/${id}/frames/${frameId}`,
  notice: (caseId: string) => call<{ text: string; source: string; delivery: string }>(`/cases/${caseId}/notice`),
  patrol: (params: { day?: string; area?: string; teams?: number }) => {
    const q = new URLSearchParams();
    if (params.day) q.set("day", params.day);
    if (params.area) q.set("area", params.area);
    if (params.teams) q.set("teams", String(params.teams));
    return call<PatrolPlan>(`/patrol/plan?${q}`);
  },
};

/** No account: the public side. Nothing here sets or needs a cookie. */
export type DashboardRow = {
  month: string; district: string; offence: string;
  found: number; rejected: number; challans: number; cancelled: number; paid: number;
  fines_inr: number; paid_inr: number; appeals: number; appeals_cancelled: number; citizen_reports: number;
};
export type Dashboard =
  | { published: false }
  | { published: true; state: string; as_of: string; demo: boolean; note: string;
      districts: Record<string, string>; offences: Record<string, { label: string; label_hi: string; section: string }>;
      rows: DashboardRow[] };

export const publicApi = {
  dashboard: () => call<Dashboard>("/public/dashboard"),
  privacy: () => call<{ two_step_sign_in: boolean; fiduciary: string; grievance: { officer: string; email: string; phone: string }; updated: string;
    retention_days: Record<string, number>; gps_keep_days: number; product: string;
    rewards: { on: boolean; amount_inr?: number } }>("/public/privacy"),
  time: () => call<{ ms: number }>("/public/time"),
  areas: () => call<Area[]>("/public/areas"),
  violations: () => call<Record<string, { label: string; label_hi: string }>>("/public/violations"),
  submit: async (meta: Record<string, unknown>, files: File[]) => {
    const form = new FormData();
    form.set("meta", JSON.stringify(meta));
    files.forEach((f) => form.append("files", f));
    const res = await fetch("/api/v1/public/reports", { method: "POST", body: form, cache: "no-store" });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new ApiError(res.status, typeof body.detail === "string" ? body.detail : "Could not send the report.");
    return body as { reference: string; key: string; message: string };
  },
  status: (reference: string, key: string) =>
    call<{ status: string; message: string; reward: ReporterReward | null }>("/public/reports/status", { method: "POST", body: JSON.stringify({ reference, key }) }),
  claimReward: (reference: string, key: string, upi: string) =>
    call<{ reward: ReporterReward }>("/public/reports/reward", { method: "POST", body: JSON.stringify({ reference, key, upi }) }),
};

export const REPORT_STATUS: Record<string, string> = {
  submitted: "New",
  warning_prepared: "Warning prepared",
  sent_for_challan: "Sent for a challan",
  not_actionable: "Not actionable",
};

export const evidenceUrl = (id: string) => `/api/v1/evidence/${id}`;
export const challanUrl = (id: string) => `/api/v1/challans/${id}/pdf`;

export const VIOLATION_LABEL: Record<string, string> = {
  no_helmet: "No helmet",
  triple_riding: "Triple riding",
  wrong_side: "Wrong side",
  red_light: "Red light",
  stop_line: "Stop line",
  no_seatbelt: "No seatbelt",
  phone_use: "Phone while driving",
  no_parking: "No parking",
};

export const STATUS_LABEL: Record<string, string> = {
  needs_plate: "Needs plate",
  ready_for_review: "Ready for review",
  more_evidence: "More evidence needed",
  approved: "Approved",
  rejected: "Rejected",
  challan_issued: "Challan issued",
  warning_issued: "Warning (warning period)",
  ai_pending: "Waiting for AI look",
  ai_cleared: "Cleared by AI",
};

export const PRODUCT_NAME = process.env.NEXT_PUBLIC_PRODUCT_NAME || "HarSadak";

// --- administration (the Indicus /admin pattern) ------------------------------------

export type OfficerRow = {
  id: string;
  username: string;
  full_name: string;
  designation: string;
  badge_no: string;
  role: string;
  jurisdiction_path: string;
  active: boolean;
  must_change_password: boolean;
  two_step: boolean;
  phone_hint: string | null;
  camera_alerts: boolean;
  last_login_at: string | null;
  created_at: string;
};
export type OutboxRow = {
  id: string; kind: string; about: string; number: string | null; status: string; channel: string | null;
  delivery: string | null; note: string | null; attempts: number; created_at: string; sent_at: string | null;
};
export type RoleRow = { role: string; label: string; permissions: string[]; grantable: boolean; state_only: boolean };
export type IntegrationRow = {
  key: string;
  name: string;
  owner: string;
  purpose: string;
  modes: string[];
  mode: string;
  fields: { key: string; label: string; hint: string }[];
  config: Record<string, string>;
  secret_label: string | null;
  secret_set: boolean;
  needs: string;
  accepts_file: boolean;
  last_test_at: string | null;
  last_test_ok: boolean | null;
  last_test_message: string | null;
};
export type AreaRow = { path: string; name: string; level: string; programme: string; programme_start: string | null; outline: null | "approximate" | "official" };
export type AuditRow = { seq: number; at: string; action: string; actor_type: string; record_type: string; detail: Record<string, unknown> };
export type AppealRow = {
  id: string;
  status: string;
  reason_code: string;
  reason: string;
  statement: string;
  created_at: string;
  challan: string;
  case_id: string;
  case: string;
  issued_by_me: boolean;
  decided_by: string | null;
  note: string | null;
};
export type Impact = {
  areas: { path: string; name: string; programme: string; start: string; deaths_per_month_before: number; deaths_per_month_after: number | null; months_before: number; months_after: number }[];
  pilot_change_pct: number | null;
  control_change_pct: number | null;
  difference_pct_points: number | null;
  note: string;
};

async function upload<T>(path: string, file: File): Promise<T> {
  const form = new FormData();
  form.set("file", file);
  const res = await fetch(`/api/v1${path}`, { method: "POST", body: form, credentials: "same-origin", cache: "no-store" });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, typeof body.detail === "string" ? body.detail : "Upload failed.");
  return body as T;
}

export const adminApi = {
  officers: (area?: string) => call<OfficerRow[]>(`/officers${area ? `?area=${encodeURIComponent(area)}` : ""}`),
  roles: () => call<RoleRow[]>("/officers/roles"),
  createOfficer: (body: Record<string, string>) =>
    call<OfficerRow & { temporary_password: string }>("/officers", { method: "POST", body: JSON.stringify(body) }),
  updateOfficer: (id: string, body: Record<string, unknown>) =>
    call<OfficerRow>(`/officers/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  resetTwoStep: (id: string) => call<{ ok: boolean }>(`/officers/${id}/reset-two-step`, { method: "POST" }),
  resetPassword: (id: string) => call<{ temporary_password: string }>(`/officers/${id}/reset-password`, { method: "POST" }),
  integrations: () => call<IntegrationRow[]>("/settings/integrations"),
  saveIntegration: (key: string, body: { mode: string; config: Record<string, string>; secret?: string }) =>
    call<IntegrationRow>(`/settings/integrations/${key}`, { method: "PUT", body: JSON.stringify(body) }),
  testIntegration: (key: string) => call<IntegrationRow>(`/settings/integrations/${key}/test`, { method: "POST" }),
  importSites: (f: File) => upload<{ added: number; updated: number; skipped: number }>("/settings/integrations/irad/import", f),
  importCrashes: (f: File) => upload<{ added: number; updated: number; skipped: number }>("/settings/integrations/irad/crash-import", f),
  features: () => call<{ key: string; label: string; description: string; enabled: boolean }[]>("/settings/features"),
  setFeature: (key: string, enabled: boolean) => call(`/settings/features/${key}`, { method: "PUT", body: JSON.stringify({ enabled }) }),
  policies: () => call<{ warning_period_end: string | null; warning_period_active: boolean }>("/settings/policies"),
  setPolicies: (warning_period_end: string | null) =>
    call<{ warning_period_end: string | null; warning_period_active: boolean }>("/settings/policies", {
      method: "PUT",
      body: JSON.stringify({ warning_period_end }),
    }),
  citizenChallans: () => call<CitizenChallanRules>("/settings/policies/citizen-challans"),
  rewards: () => call<RewardSummary>("/settings/rewards"),
  setRewards: (r: RewardRules) => call<RewardRules>("/settings/rewards", { method: "PUT", body: JSON.stringify(r) }),
  /** The payment list holds UPI IDs: downloaded straight to a file, never kept in the page. */
  rewardBatch: async () => {
    const res = await fetch("/api/v1/settings/rewards/batch", { method: "POST", credentials: "same-origin", cache: "no-store" });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new ApiError(res.status, typeof body.detail === "string" ? serverText(currentLang(), body.detail) : res.statusText);
    }
    return { batch: res.headers.get("X-Batch") ?? "rewards", file: await res.blob() };
  },
  rewardsPaid: (batch: string, paid_ref: string) =>
    call<{ paid: number }>(`/settings/rewards/batch/${encodeURIComponent(batch)}/paid`, { method: "POST", body: JSON.stringify({ paid_ref }) }),
  setCitizenChallans: (r: CitizenChallanRules) =>
    call<CitizenChallanRules>("/settings/policies/citizen-challans", { method: "PUT", body: JSON.stringify(r) }),
  areas: () => call<AreaRow[]>("/settings/areas"),
  importBoundaries: (f: File) => upload<{ added: number; updated: number; skipped: number }>("/settings/areas/boundaries", f),
  setArea: (path: string, programme: string, programme_start: string | null) =>
    call<AreaRow>(`/settings/areas/${path}`, { method: "PUT", body: JSON.stringify({ programme, programme_start }) }),
  outbox: () =>
    call<{ counts: { kind: string; status: string; count: number }[]; notes: Record<string, string>; recent: OutboxRow[] }>("/settings/outbox"),
  dispatch: () => call<{ held: number; sent: number; failed?: number }>("/settings/outbox/dispatch", { method: "POST" }),
  nicBatches: () => call<{ waiting: number; batches: NicBatch[] }>("/settings/echallan/batches"),
  nicMake: () => call<NicBatch>("/settings/echallan/batches", { method: "POST" }),
  nicUploaded: (id: string) => call<NicBatch>(`/settings/echallan/batches/${id}/uploaded`, { method: "POST" }),
  nicNumbers: (id: string, csv: string) =>
    call<{ recorded: number; not_in_this_file: string[] }>(`/settings/echallan/batches/${id}/numbers`, { method: "POST", body: JSON.stringify({ csv }) }),
  helplineKey: () => call<{ key: string; address: string }>("/settings/integrations/helpline/key", { method: "POST" }),
  audit: (before?: number) => call<{ entries: AuditRow[]; next_before: number | null }>(`/audit/log${before ? `?before=${before}` : ""}`),
  verify: () => call<{ ok: boolean; entries: number; first_bad_seq: number | null }>("/audit/verify"),
  appeals: () => call<AppealRow[]>("/appeals"),
  decideAppeal: (id: string, decision: "upheld" | "cancelled", note: string) =>
    call<{ status: string }>(`/appeals/${id}/decision`, { method: "POST", body: JSON.stringify({ decision, note }) }),
  impact: () => call<Impact>("/results/impact"),
  accuracy: (area?: string) => call<Accuracy>(`/results/accuracy${area ? `?area=${encodeURIComponent(area)}` : ""}`),
  plates: (area?: string) => call<PlateScores>(`/results/plates${area ? `?area=${encodeURIComponent(area)}` : ""}`),
  marks: (area?: string) => call<MarksScore>(`/results/marks${area ? `?area=${encodeURIComponent(area)}` : ""}`),
  workload: (area?: string) => call<Workload>(`/results/workload${area ? `?area=${encodeURIComponent(area)}` : ""}`),
  repeatOffenders: (days: number, atLeast: number, area?: string) =>
    call<{ days: number; at_least: number; vehicles: RepeatVehicle[] }>(
      `/results/repeat-offenders?days=${days}&at_least=${atLeast}${area ? `&area=${encodeURIComponent(area)}` : ""}`),
  cameras: () => call<CameraRow[]>("/cameras"),
  cameraHealth: () => call<CameraHealth[]>("/cameras/health"),
  sendGps: (id: string, fixes: GpsFix[]) =>
    call<{ stored: number }>(`/cameras/${encodeURIComponent(id)}/gps`, { method: "POST", body: JSON.stringify({ fixes }) }),
  createCamera: (body: Record<string, string>) => call<CameraRow>("/cameras", { method: "POST", body: JSON.stringify(body) }),
  serverHealth: (run = false) =>
    call<{ checks: { key: string; label: string; ok: boolean | null; detail: string; since?: string }[]; recipients: number }>(
      `/settings/server-health${run ? "?run=true" : ""}`),
  retention: () => call<Retention>("/settings/retention"),
  setRetention: (r: Partial<Record<string, number>>) => call<Retention>("/settings/retention", { method: "PUT", body: JSON.stringify(r) }),
  publicDashboard: () => call<{ on: boolean; note: string }>("/settings/policies/public-dashboard"),
  setPublicDashboard: (on: boolean, note: string) =>
    call<{ on: boolean; note: string }>("/settings/policies/public-dashboard", { method: "PUT", body: JSON.stringify({ on, note }) }),
  nicPayments: (csv: string) =>
    call<{ recorded: number; not_found: string[]; unreadable_rows: number }>("/settings/echallan/payments", { method: "POST", body: JSON.stringify({ csv }) }),
  setZones: (id: string, zones: Zones) =>
    call<CameraRow>(`/cameras/${encodeURIComponent(id)}/zones`, { method: "PUT", body: JSON.stringify(zones) }),
  setLanes: (id: string, lanes: Lane[]) =>
    call<CameraRow>(`/cameras/${encodeURIComponent(id)}/lanes`, { method: "PUT", body: JSON.stringify({ lanes }) }),
  uploadSnapshot: (id: string, f: File) => upload<CameraRow>(`/cameras/${encodeURIComponent(id)}/snapshot`, f),
  surveyCamera: (id: string, body: Record<string, unknown>) =>
    call<CameraRow>(`/cameras/${id}/location`, { method: "PUT", body: JSON.stringify(body) }),
};

export const ownerApi = {
  lookup: (number: string, plate: string) =>
    call<{
      number: string;
      status: string;
      demo: boolean;
      offence: string;
      section: string;
      fine_inr: number;
      place: string;
      observed_at: string;
      issued_at: string;
      approved_by: { designation: string; badge_no: string };
      evidence: { jpeg_base64: string; boxes: Box[]; sha256: string };
      pay_url: string;
      appeal: null | { status: string; note: string | null };
      appeal_reasons: Record<string, string>;
    }>("/public/challans/lookup", { method: "POST", body: JSON.stringify({ number, plate }) }),
  appeal: (number: string, plate: string, reason_code: string, statement: string) =>
    call<{ status: string; message: string }>("/public/challans/appeal", {
      method: "POST",
      body: JSON.stringify({ number, plate, reason_code, statement }),
    }),
};

/** The Indicus usePermissions().can(), from the permissions the server sent with /me. */
export const can = (o: Officer | null | undefined, perm: string) => !!o?.permissions.includes(perm);

export const ROLE_NAME: Record<string, string> = {
  viewer: "Viewer",
  reviewer: "Reviewer",
  supervisor: "Supervisor",
  admin: "Administrator",
  state_admin: "State administrator",
  auditor: "Auditor",
  field: "Field staff",
};

// ---------------------------------------------------------------- patrol vehicles and duty

export type Approval = "ok" | "expiring" | "expired" | "missing" | "police";
export type VehicleRow = {
  id: string; registration: string; name: string; jurisdiction_path: string; operator: "own" | "police";
  authorisation_ref: string | null; authorisation_expires: string | null; authorisation: Approval; active: boolean;
  cameras: { id: string; mount: string | null; name: string; state: string; approval: Approval }[];
};
export type Connection = {
  id: string; name: string; kind: string; jurisdiction_path: string; ingest: "stream" | "depot"; enabled: boolean;
  stream: string | null; vehicle_id: string | null; mount: string | null; device_approval_ref: string | null;
  device_approval_expires: string | null; approval: Approval;
};
export type Assignment = { shift: string; window: string; stay_minutes: number; site_id: string; site: string;
  area: string; note: string; lat: number | null; lon: number | null; day: string };
export type Duty = {
  id: string; vehicle: { id: string; registration: string; name: string } | null; bodycam_id: string | null;
  jurisdiction_path: string; assignment: Assignment | null; started_at: string; ended_at: string | null;
  phone_clock_offset_ms: number | null; marks: number; officer?: string; badge?: string;
};

export const fleetApi = {
  vehicles: () => call<VehicleRow[]>("/fleet/vehicles"),
  addVehicle: (body: Record<string, unknown>) => call<VehicleRow>("/fleet/vehicles", { method: "POST", body: JSON.stringify(body) }),
  changeVehicle: (id: string, body: Record<string, unknown>) =>
    call<VehicleRow>(`/fleet/vehicles/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  connections: () => call<Connection[]>("/fleet/connections"),
  connect: (id: string, body: Record<string, unknown>) =>
    call<Connection>(`/fleet/connections/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(body) }),
  shifts: (day?: string) => call<Duty[]>(`/fleet/shifts${day ? `?day=${day}` : ""}`),
  dutyVehicles: () => call<{ id: string; registration: string; name: string }[]>("/fleet/duty/vehicles"),
  duty: () => call<Duty | null>("/fleet/duty"),
  start: (body: { vehicle_id?: string; bodycam_id?: string; clock_offset_ms: number | null }) =>
    call<Duty>("/fleet/duty/start", { method: "POST", body: JSON.stringify(body) }),
  mark: (body: { at: string; violation: string; lat?: number; lon?: number }) =>
    call<{ marks: number }>("/fleet/duty/marks", { method: "POST", body: JSON.stringify(body) }),
  gps: (fixes: GpsFix[]) => call<{ stored: number }>("/fleet/duty/gps", { method: "POST", body: JSON.stringify({ fixes }) }),
  end: () => call<Duty>("/fleet/duty/end", { method: "POST" }),
};

export type Capture = {
  in_app: true; sealed: boolean; seconds: number; marked: boolean;
  clock: { status: "ok" | "corrected" | "bad" | "unknown"; offset_ms?: number; text: string };
  moments: { t: number; at: string; where: { lat: number; lon: number; accuracy_m: number | null; gap_s: number } | null }[];
  gps: "yes" | "none"; accuracy_m: number | null; in_chosen_area: "yes" | "no" | "unknown"; note: string;
};
