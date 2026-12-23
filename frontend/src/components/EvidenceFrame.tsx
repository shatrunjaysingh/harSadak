"use client";

import { useT } from "@/lib/i18n";
import { useState } from "react";
import { evidenceUrl, type Box } from "@/lib/api";

const COLOUR: Record<string, string> = { motorcycle: "#2563eb", person: "#047857", no_helmet: "#be123c", helmet: "#047857", plate: "#b45309" };

/** A stored frame with the detector's boxes drawn over it, scaled with the image. */
export function EvidenceFrame({ frameId, boxes }: { frameId: string; boxes: Box[] }) {
  const t = useT();
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  return (
    <div className="relative overflow-hidden rounded-md" style={{ background: "#000" }}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={evidenceUrl(frameId)}
        alt={t("Evidence frame")}
        className="block w-full"
        onLoad={(e) => setSize({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
      />
      {size && (
        <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox={`0 0 ${size.w} ${size.h}`} preserveAspectRatio="none">
          {boxes.map((b, i) => {
            const [x1, y1, x2, y2] = b.box;
            const c = COLOUR[b.label] ?? "#f2b705";
            const small = b.label !== "motorcycle";
            return (
              <g key={i}>
                <rect x={x1} y={y1} width={x2 - x1} height={y2 - y1} fill="none" stroke={c} strokeWidth={Math.max(2, size.w / 400)} />
                <rect x={x1} y={small ? y2 : y1 - size.h / 28} width={(b.label.length + 4) * (size.h / 62)} height={size.h / 28} fill={c} />
                <text x={x1 + 4} y={small ? y2 + size.h / 40 : y1 - size.h / 110} fill="#fff" fontSize={size.h / 42} fontFamily="monospace">
                  {b.label}{b.score != null ? ` ${Math.round(b.score * 100)}` : ""}
                </text>
              </g>
            );
          })}
        </svg>
      )}
    </div>
  );
}
