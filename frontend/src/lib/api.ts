/**
 * The backend, through the same origin (next.config.mjs rewrites /api).
 * The session lives in an HttpOnly cookie: this code never sees or stores a token,
 * and nothing personal is put in a URL.
 */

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
      message = typeof body.detail === "string" ? body.detail : message;
    } catch {}
    if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/")) {
      window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`;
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
  role: "reviewer" | "supervisor" | "admin";
  jurisdiction_path: string;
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

export type CaseDetail = Omit<CaseSummary, "detections"> & {
  detections: Detection[];
  camera: { id: string; name: string; place: string; kind: string; device_approval_ref: string | null };
  offence: { label: string; label_hi: string; section: string; fine_inr: number };
  evidence_hashes: string[];
  lookup: null | { plate: string; found: boolean; vehicle: Record<string, string> | null; source: string; looked_up_at: string };
  decisions: { decision: string; reason_code: string | null; reason_text: string | null; officer: string; badge_no: string; decided_at: string }[];
  challan: null | { id: string; number: string; demo: boolean; pdf_sha256: string; issued_at: string };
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

export type Area = { path: string; name: string; level: "state" | "district" | "zone" };

export type Results = {
  cases: number;
  by_status: Record<string, number>;
  by_violation: Record<string, number>;
  reject_reasons: Record<string, number>;
  approval_rate: number | null;
};

export const api = {
  authConfig: () => call<{ product_name: string; demo_mode: boolean }>("/auth/config"),
  login: (username: string, password: string) =>
    call<Officer>("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) }),
  logout: () => call<{ ok: boolean }>("/auth/logout", { method: "POST" }),
  me: () => call<Officer>("/auth/me"),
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

export const evidenceUrl = (id: string) => `/api/v1/evidence/${id}`;
export const challanUrl = (id: string) => `/api/v1/challans/${id}/pdf`;

export const VIOLATION_LABEL: Record<string, string> = {
  no_helmet: "No helmet",
  triple_riding: "Triple riding",
  wrong_side: "Wrong side",
};

export const STATUS_LABEL: Record<string, string> = {
  needs_plate: "Needs plate",
  ready_for_review: "Ready for review",
  more_evidence: "More evidence needed",
  approved: "Approved",
  rejected: "Rejected",
  challan_issued: "Challan issued",
};

export const PRODUCT_NAME = process.env.NEXT_PUBLIC_PRODUCT_NAME || "HarSadak";
