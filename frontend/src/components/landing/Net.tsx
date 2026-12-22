"use client";

import { useEffect, useRef } from "react";

/**
 * The particle net behind the page: a field of faint points joined where they
 * are close, denser near the head artwork at the top right and the glow at
 * the bottom left. Drawn once at mount and on resize; it does not animate, so
 * it costs nothing while the page is read and nothing under reduced motion.
 * Seeded, so the picture is the same on every visit.
 */
export function Net() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    function draw() {
      if (!canvas) return;
      const parent = canvas.parentElement;
      const W = parent?.clientWidth ?? window.innerWidth;
      const H = parent?.clientHeight ?? window.innerHeight;
      const scale = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = W * scale;
      canvas.height = H * scale;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.setTransform(scale, 0, 0, scale, 0, 0);
      ctx.clearRect(0, 0, W, H);
      let s = 11;
      const rnd = () => {
        s = (s * 16807) % 2147483647;
        return s / 2147483647;
      };
      const count = Math.round((W * H) / 9000);
      const pts = Array.from({ length: count }, () => ({ x: rnd() * W, y: rnd() * H, r: 0.8 + rnd() * 1.8 }));
      const bright = (p: { x: number; y: number }) => {
        const d1 = Math.hypot(p.x - W * 0.86, p.y - 220) / 560;
        const d2 = Math.hypot(p.x - 40, p.y - H) / 700;
        return Math.max(0.08, 1 - Math.min(d1, d2));
      };
      for (let i = 0; i < pts.length; i++) {
        for (let j = i + 1; j < pts.length; j++) {
          const p = pts[i];
          const q = pts[j];
          const d = Math.hypot(p.x - q.x, p.y - q.y);
          if (d < 130) {
            ctx.strokeStyle = `rgba(127,184,255,${0.35 * (1 - d / 130) * Math.min(bright(p), bright(q))})`;
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(p.x, p.y);
            ctx.lineTo(q.x, q.y);
            ctx.stroke();
          }
        }
      }
      for (const p of pts) {
        ctx.fillStyle = `rgba(160,205,255,${0.9 * bright(p)})`;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    draw();
    window.addEventListener("resize", draw);
    return () => window.removeEventListener("resize", draw);
  }, []);
  return <canvas ref={ref} className="lp-net" aria-hidden />;
}
