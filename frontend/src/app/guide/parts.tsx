"use client";

/**
 * Printable guides: Hindi first, English under it, like the citizen pages. Screen labels
 * are written exactly as the screen shows them in each language (lib/hi.ts), so an
 * officer finds the button the guide names. Public pages: no sign-in, no data.
 */

import Link from "next/link";
import { Printer } from "lucide-react";
import { Wordmark } from "@/components/Logo";

/** A button or heading as it appears on screen, in both languages. */
export function UI({ hi, en }: { hi: string; en: string }) {
  return <b className="guide-ui">{hi} / {en}</b>;
}

export function Step({ n, hi, en }: { n?: number; hi: React.ReactNode; en: React.ReactNode }) {
  return (
    <li className="guide-step">
      {n != null && <span className="guide-n">{n}</span>}
      <div>
        <p lang="hi">{hi}</p>
        <p className="guide-en">{en}</p>
      </div>
    </li>
  );
}

/** id: the anchor the help button on each screen opens (OfficerShell helpFor). */
export function Part({ id, hi, en, children }: { id?: string; hi: string; en: string; children: React.ReactNode }) {
  return (
    <section className="guide-part" id={id}>
      <h2><span lang="hi">{hi}</span> <span className="guide-en">/ {en}</span></h2>
      <ol>{children}</ol>
    </section>
  );
}

export function Note({ hi, en }: { hi: React.ReactNode; en: React.ReactNode }) {
  return (
    <div className="guide-note">
      <p lang="hi">{hi}</p>
      <p className="guide-en">{en}</p>
    </div>
  );
}

export function GuidePage({ hi, en, who, children }: { hi: string; en: string; who: string; children: React.ReactNode }) {
  return (
    <div className="guide min-h-screen px-5 py-6">
      <div className="mx-auto max-w-3xl">
        <div className="guide-noprint mb-5 flex items-center justify-between gap-3">
          <Link href="/guide"><Wordmark size={28} /></Link>
          <div className="flex gap-2">
            <Link href="/guide" className="btn-ghost">सभी मार्गदर्शिकाएँ / All guides</Link>
            <button className="btn-primary inline-flex items-center gap-1.5" onClick={() => window.print()}>
              <Printer size={15} /> प्रिंट करें / Print
            </button>
          </div>
        </div>
        <header className="guide-head">
          <div className="guide-who">{who}</div>
          <h1><span lang="hi">{hi}</span><br /><span className="guide-en">{en}</span></h1>
        </header>
        {children}
        <footer className="guide-foot">
          <span lang="hi">स्क्रीन पर भाषा बदलें: बाएँ मेनू के नीचे या साइन-इन पेज पर English / हिन्दी।</span>{" "}
          <span className="guide-en">Switch the screen&apos;s language: English / हिन्दी at the bottom of the left menu, or on the sign-in page.</span>
        </footer>
      </div>
    </div>
  );
}
