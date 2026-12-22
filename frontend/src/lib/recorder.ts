import { publicApi } from "@/lib/api";

/**
 * The phone's clock against the server's, in ms (phone - server; positive: phone ahead).
 * Three round trips, keeping the quickest, and assuming the reply took half of it.
 */
export async function clockOffset(): Promise<number | null> {
  let best: { rtt: number; offset: number } | null = null;
  for (let i = 0; i < 3; i++) {
    try {
      const t0 = Date.now();
      const { ms } = await publicApi.time();
      const t1 = Date.now();
      const rtt = t1 - t0;
      if (!best || rtt < best.rtt) best = { rtt, offset: (t0 + t1) / 2 - ms };
    } catch {
      /* no network: the recording says the clock was not checked */
    }
  }
  return best && best.rtt < 5000 ? Math.round(best.offset) : null;
}

/** What this browser can record into: MP4 on iPhones, WebM elsewhere. */
export function recordingType(): string | null {
  if (typeof MediaRecorder === "undefined") return null;
  for (const t of ["video/mp4;codecs=avc1", "video/mp4", "video/webm;codecs=vp8", "video/webm"]) {
    if (MediaRecorder.isTypeSupported(t)) return t;
  }
  return null;
}

export async function sha256(blob: Blob): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  return Array.from(new Uint8Array(d)).map((b) => b.toString(16).padStart(2, "0")).join("");
}
