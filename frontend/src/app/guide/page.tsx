import Link from "next/link";
import { Wordmark } from "@/components/Logo";

const GUIDES = [
  { href: "/guide/reviewer", hi: "समीक्षा अधिकारी", en: "Reviewing officers", hiWhat: "मामला खोलना, प्लेट जाँचना, निर्णय, नागरिक रिपोर्ट, अपील", enWhat: "Opening a case, checking the plate, deciding, citizen reports, appeals" },
  { href: "/guide/field", hi: "गश्ती दल / बॉडी कैमरा", en: "Patrol crews / body cameras", hiWhat: "ड्यूटी शुरू करना, GPS, उल्लंघन चिह्नित करना, शिफ़्ट समाप्त", enWhat: "Going on duty, GPS, marking violations, ending the shift" },
  { href: "/guide/admin", hi: "राज्य / ज़िला प्रशासक", en: "State / district administrators", hiWhat: "खाते, कैमरे, नियम, पुरस्कार, NIC फ़ाइलें, ऑडिट, सर्वर", enWhat: "Accounts, cameras, rules, rewards, NIC files, audit, server" },
];

export default function Guides() {
  return (
    <div className="min-h-screen px-5 py-8">
      <div className="mx-auto max-w-2xl">
        <Link href="/login"><Wordmark size={30} /></Link>
        <h1 className="mt-6 text-xl font-bold"><span lang="hi">उपयोग मार्गदर्शिका</span> <span className="text-muted font-medium">/ User guides</span></h1>
        <p className="subtle mt-1"><span lang="hi">प्रशिक्षण के लिए छापें: हर एक A4 के एक-दो पन्ने।</span> Print for training: one or two A4 pages each.</p>
        <div className="mt-5 grid gap-3">
          {GUIDES.map((g) => (
            <Link key={g.href} href={g.href} className="card block p-4 hover:border-accent">
              <div className="font-semibold"><span lang="hi">{g.hi}</span> <span className="text-muted font-medium">/ {g.en}</span></div>
              <div className="mt-1 text-sm" lang="hi">{g.hiWhat}</div>
              <div className="text-sm text-muted">{g.enWhat}</div>
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}
