"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Wordmark } from "@/components/Logo";
import { publicApi } from "@/lib/api";

type P = Awaited<ReturnType<typeof publicApi.privacy>>;

const missing = (v: string) => !v || v.startsWith("CHANGE-ME");

/** The privacy notice, in plain words. The retention periods shown are the ones in force. */
export default function PrivacyPage() {
  const [p, setP] = useState<P | null>(null);
  useEffect(() => { publicApi.privacy().then(setP, () => setP(null)); }, []);
  const d = p?.retention_days;
  const who = p && !missing(p.fiduciary) ? p.fiduciary : "The state department that runs this system";
  const yrs = (n?: number) => (n == null ? "—" : n >= 365 && n % 365 === 0 ? `${n / 365} year${n === 365 ? "" : "s"}` : `${n} days`);

  return (
    <div className="min-h-screen px-5 py-6">
      <article className="mx-auto max-w-2xl text-sm2 leading-relaxed">
        <Link href="/"><Wordmark size={30} /></Link>
        <h1 className="h-page mt-6">Privacy notice</h1>
        <p className="subtle mt-1">गोपनीयता सूचना · How your personal data is used{p ? `, updated ${p.updated}` : ""}</p>

        <h2 className="mt-6 text-base font-semibold">Who is responsible</h2>
        <p>{who} decides why and how this data is used: it is the Data Fiduciary under the Digital Personal Data Protection Act 2023. The system runs on the state&apos;s own servers in India.</p>

        <h2 className="mt-6 text-base font-semibold">What is collected, and why</h2>
        <ul className="mt-1 list-disc space-y-1.5 pl-5">
          <li><b>Road cameras and patrol vehicles</b> record traffic to find violations of the Motor Vehicles Act. Faces are blurred before anyone sees a picture. The system keeps the picture of a violation, the vehicle number, the place (GPS) and the time.</li>
          <li><b>The vehicle&apos;s registration record</b> (owner&apos;s name, address, mobile) is looked up in VAHAN only after an officer has confirmed the number, and only to send the warning or challan. Officers do not see the owner&apos;s name, address or mobile on screen.</li>
          <li><b>If you report a violation</b>: your recording, its GPS position and time, and, if you give it, your mobile number to tell you the outcome. You report by choice. The vehicle owner is never told who reported.</li>
          {p?.rewards?.on && (
            <li><b>If your report earns a reward</b>: the UPI ID you give to claim it, kept encrypted, used only to pay it, and deleted once it is paid. Your mobile number is kept until the reward is paid or closed, so you can be told. We ask for nothing unless a reward is earned.</li>
          )}
          <li><b>If you received a challan</b> and look it up or appeal: what you type in, to find it and decide the appeal.</li>
          <li><b>Officers and patrol crews</b>: their accounts, every action they take (in a tamper-evident log), and the patrol vehicle&apos;s position while on duty.</li>
        </ul>
        <p className="mt-2">Nothing is used for anything else: not for advertising, not sold, not shared outside the purposes below.</p>

        <h2 className="mt-6 text-base font-semibold">Who decides</h2>
        <p>No challan is issued by a machine. A police officer looks at every case and decides; a different officer decides an appeal. An AI model may give the officer a second opinion on a picture, and may close a case it clearly finds empty, but it never issues, approves or fines.</p>

        <h2 className="mt-6 text-base font-semibold">Who it is shared with</h2>
        <ul className="mt-1 list-disc space-y-1.5 pl-5">
          <li><b>NIC e-Challan / Parivahan</b> (Government of India): the challan, so it can be paid and enforced.</li>
          <li><b>VAHAN</b>: the vehicle number, to find the registered owner.</li>
          <li><b>The messaging service</b> (Indicus, on the state&apos;s account), which sends the SMS or WhatsApp: the mobile number and the message.</li>
          <li><b>The AI second look</b> (through Indicus): a cropped picture of the vehicle with faces blurred, and the case number. No name, address or mobile.</li>
          {p?.rewards?.on && <li><b>The state&apos;s paying office</b>, for an earned reward: your UPI ID, the report reference and the amount.</li>}
          <li><b>Courts</b>, when a challan is contested there.</li>
        </ul>

        <h2 className="mt-6 text-base font-semibold">How long it is kept</h2>
        <table className="mt-2 w-full">
          <tbody>
            {[
              ["Cases an officer rejected", yrs(d?.rejected)],
              ["Cases that became a challan (after any appeal is closed)", yrs(d?.challan)],
              ["Citizen reports that did not become a challan", yrs(d?.reports)],
              ["A reporter's mobile number", yrs(d?.contact)],
              ["Plate pictures used to improve number reading", yrs(d?.plate_crops)],
              ["Patrol vehicles' live position", p ? `${p.gps_keep_days} days` : "—"],
            ].map(([k, v]) => (
              <tr key={k} style={{ borderTop: "1px solid var(--border)" }}><td className="py-1.5 pr-3">{k}</td><td className="py-1.5 text-right tabular-nums">{v}</td></tr>
            ))}
          </tbody>
        </table>
        <p className="mt-2">After that the pictures, the vehicle number and the owner&apos;s details are deleted. Only counts remain (which offence, which district, when), for the <Link className="underline" href="/dashboard">public figures</Link>. The log of officers&apos; actions is kept, without the deleted data. Encrypted backups are replaced within 14 days.</p>

        <h2 className="mt-6 text-base font-semibold">How it is protected</h2>
        <p>Owners&apos; and reporters&apos; details are encrypted in the database. Officers see only cases in their own area{p?.two_step_sign_in ? ", sign in with a password and a code from their phone," : ""} and every action they take is recorded. Evidence files are fingerprinted, so any change is detected.</p>

        <h2 className="mt-6 text-base font-semibold">Your rights</h2>
        <p>You can ask what data about you is held, ask for a mistake to be corrected, and complain if you think it was misused. Some rights may be limited where the data is needed to enforce traffic law (DPDP Act, Section 17), but you can always contest a challan through its appeal, and always complain. If you are not satisfied with the answer, you can go to the Data Protection Board of India.</p>
        <div className="card mt-3 p-4">
          <div className="label">Grievance officer</div>
          {p && !missing(p.grievance.officer) ? (
            <>
              <div>{p.grievance.officer}</div>
              {!missing(p.grievance.email) && <div><a className="underline" href={`mailto:${p.grievance.email}`}>{p.grievance.email}</a></div>}
              {!missing(p.grievance.phone) && <div>{p.grievance.phone}</div>}
            </>
          ) : <div className="text-muted">To be named by the state before this system is used for real.</div>}
        </div>
        <p className="mt-6 text-xs2 text-muted">Contest a challan: <Link className="underline" href="/challan">open your challan</Link>. Report a violation: <Link className="underline" href="/report">report</Link>.</p>
      </article>
    </div>
  );
}
