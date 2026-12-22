"use client";

import { Download } from "lucide-react";
import { useEffect, useState } from "react";

type InstallEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> };

/** On the citizen pages only: registers the service worker and offers "Install app".
 *  Android/Chrome shows its own install prompt; on iPhone we explain the Share menu. */
export function Installable() {
  const [prompt, setPrompt] = useState<InstallEvent | null>(null);
  const [ios, setIos] = useState(false);
  const [hint, setHint] = useState(false);
  const [installed, setInstalled] = useState(false);

  useEffect(() => {
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
    const standalone = window.matchMedia("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone;
    setInstalled(!!standalone);
    setIos(/iphone|ipad|ipod/i.test(navigator.userAgent));
    const onPrompt = (e: Event) => { e.preventDefault(); setPrompt(e as InstallEvent); };
    const onInstalled = () => setInstalled(true);
    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => { window.removeEventListener("beforeinstallprompt", onPrompt); window.removeEventListener("appinstalled", onInstalled); };
  }, []);

  if (installed || (!prompt && !ios)) return null;
  return (
    <div className="relative">
      <button
        type="button"
        className="flex items-center gap-1.5 text-sm2"
        style={{ color: "var(--accent)" }}
        onClick={async () => {
          if (prompt) { await prompt.prompt(); await prompt.userChoice; setPrompt(null); }
          else setHint(!hint);
        }}
      >
        <Download size={15} /> Install app
      </button>
      {hint && (
        <div className="card absolute right-0 z-10 mt-2 w-64 p-3 text-xs2">
          On iPhone: tap <b>Share</b> at the bottom of Safari, then <b>Add to Home Screen</b>.
        </div>
      )}
    </div>
  );
}
