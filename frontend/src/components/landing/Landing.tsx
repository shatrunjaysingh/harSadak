"use client";

import {
  Bike,
  BookOpen,
  Camera,
  ChartColumn,
  CircleParking,
  DatabaseBackup,
  Gift,
  Languages,
  ClipboardCheck,
  Database,
  FileCheck,
  KeyRound,
  Lock,
  MapPinned,
  MoveLeft,
  ScanSearch,
  ShieldCheck,
  Shuffle,
  Smartphone,
  TrafficCone,
  Truck,
  UserCheck,
  Users,
  Video,
  type LucideIcon,
} from "lucide-react";
import localFont from "next/font/local";
import Link from "next/link";
import { Mark } from "@/components/Logo";
import { PRODUCT_NAME } from "@/lib/api";
import { Net } from "./Net";
import "./landing.css";

// The same faces and the same night-scene look as the Indicus front page
// (landing.css is shared), with this product's own content.
const display = localFont({
  src: [{ path: "../../app/fonts/sora-variable.woff2", weight: "500 800", style: "normal" }],
  variable: "--font-lp-display",
  display: "swap",
});
const body = localFont({
  src: [{ path: "../../app/fonts/source-sans-3-variable.woff2", weight: "400 700", style: "normal" }],
  variable: "--font-lp-body",
  display: "swap",
});

type Item = { name: string; tag: string; tone: "" | "g" | "v" | "a" | "r" | "b"; dot: string; tagline: string; points: string[]; icon: LucideIcon };

// Only what the product does today or is plainly marked as later. A state official
// reads this page; it must not promise what the system behind it cannot do.
const CATCHES: Item[] = [
  {
    name: "No helmet",
    tag: "Rider and pillion",
    tone: "a",
    dot: "#ffb547",
    tagline: "Nearly one in three road deaths in India is a rider without a helmet.",
    points: ["Checks every rider on a two-wheeler, pillion included", "Plate read and matched to the registered vehicle", "Faces blurred in everything saved"],
    icon: ShieldCheck,
  },
  {
    name: "Triple riding",
    tag: "Two-wheelers",
    tone: "v",
    dot: "#9d8fff",
    tagline: "Three or more on one bike, counted frame by frame.",
    points: ["Counted over several frames, not one lucky still", "The clearest frame kept as evidence", "Booked under Sections 128 and 194C"],
    icon: Bike,
  },
  {
    name: "Wrong side",
    tag: "All vehicles",
    tone: "r",
    dot: "#ff5c7a",
    tagline: "A vehicle moving against the lane, tracked across the clip.",
    points: ["Lane directions drawn once per camera", "Direction measured over the whole track", "Booked under Section 184"],
    icon: MoveLeft,
  },
  {
    name: "Red light and stop line",
    tag: "Junctions",
    tone: "r",
    dot: "#ff5c7a",
    tagline: "Crossing after the signal has been red for a moment, not caught by the change.",
    points: ["The signal lamp read from the camera itself", "Two frames: before the line on red, and past it", "Stopping over the line counted separately"],
    icon: TrafficCone,
  },
  {
    name: "No parking",
    tag: "Fixed cameras",
    tone: "b",
    dot: "#5ce1ff",
    tagline: "Standing in a marked zone for longer than the limit.",
    points: ["Zones drawn once per camera", "Minutes counted, not a single photo", "Booked under Sections 122 and 177A"],
    icon: CircleParking,
  },
  {
    name: "Seatbelt and phone",
    tag: "Flagged for an officer",
    tone: "g",
    dot: "#35d39a",
    tagline: "Cars coming towards the camera, close enough to see the driver.",
    points: ["A second, AI look at the driver: advice only", "Only what it sees, or is unsure of, reaches an officer", "The officer decides from the frame"],
    icon: Smartphone,
  },
];

// Enforcement that moves: the answer to riders who behave only near fixed cameras.
const MOVING = [
  { icon: Shuffle, title: "A random patrol plan every day", text: "Patrol vehicles with cameras are posted by a daily random plan, so no stretch of road is predictably unwatched." },
  { icon: Truck, title: "Crews on duty", text: "The crew starts a shift on a phone in the vehicle. Its GPS places every recording; crews mark what they see. Location only during the shift." },
  { icon: Smartphone, title: "Citizens report", text: "Anyone can record a violation in the app: no sound, time and place checked, faces blurred. Warnings first; challans only if the state allows it." },
  { icon: Gift, title: "Rewards, if the state chooses", text: "Off at first. The state can set a small reward, paid after a challan stands, with a monthly cap per person." },
];

const SOURCES = ["Fixed and Smart City CCTV", "Police-vehicle dashcams", "Body-worn cameras", "Bus cameras", "Drones (with state notification)", "Citizens' phones"];

const TRUST = [
  { icon: MapPinned, title: "Each officer sees only their area", text: "State, district or zone, set when the account is made. Cases outside it do not appear, not even as “not allowed”." },
  { icon: Lock, title: "Personal data stays secret", text: "Owner names, addresses and phone numbers are encrypted, never shown to reviewers, never logged, never sent to an AI model." },
  { icon: FileCheck, title: "A record nobody can rewrite", text: "Every detection, view and decision is in a chained log. Change one entry and the check shows exactly where." },
  { icon: Database, title: "In the state’s data centre", text: "Runs on the state’s own servers. Evidence is stored under its own fingerprint and checked every time it is opened." },
  { icon: DatabaseBackup, title: "Backups tested every month", text: "Nightly backups, restored into a scratch copy on the 1st of each month and checked. Administrators are alerted if a check fails." },
  { icon: ChartColumn, title: "Results in public", text: "A public dashboard shows what the cameras found and what came of it, by month and district. No personal data." },
  { icon: Languages, title: "Hindi or English", text: "Every officer screen works in Hindi or English, and the owner's notice on the challan is printed in Hindi and English." },
];

const STEPS: [string, string][] = [
  ["Detect", "A camera flags a possible violation."],
  ["Check plate", "Matched to the VAHAN record: make and colour."],
  ["Officer", "Approves or rejects each case, by name."],
  ["e-Challan", "Issued through NIC, with the evidence."],
  ["Notice", "SMS or WhatsApp, and a printed notice in Hindi and English."],
  ["Pay or appeal", "Online, with the evidence shown."],
];

const SAFEGUARDS: [string, string][] = [
  ["Officer approves every challan", "The system only prepares cases. An officer approves, by name."],
  ["Right owner, every time", "The officer types each plate, then checks make and colour against the registration record."],
  ["Warning period first", "The state sets a warning period. Until it ends, cameras send warnings, not fines."],
  ["Plates only", "No face recognition. Faces and bystanders are blurred."],
  ["Data stays with the state", "State data centre, and a tamper-evident record of every action."],
  ["Results measured honestly", "Compared with control areas, using IRAD crash data."],
];

function Row({ icon: Icon, children, note }: { icon: LucideIcon; children: React.ReactNode; note?: string }) {
  return (
    <div className="lp-row">
      <i>
        <Icon size={15} />
      </i>
      <span>
        {children}
        {note && <small>{note}</small>}
      </span>
    </div>
  );
}

function Wire({ cls, color }: { cls: string; color: string }) {
  return (
    <svg className={`lp-wire ${cls}`} viewBox="0 0 72 24" aria-hidden style={{ color }}>
      <path d="M2 12 H58" stroke="currentColor" />
      <path d="M52 5 L62 12 L52 19 Z" fill="currentColor" stroke="none" />
      <circle cx="26" cy="12" r="4" fill="#fff" />
    </svg>
  );
}

function SignIn({ large = false }: { large?: boolean }) {
  return (
    <Link href="/login" className={`lp-btn lp-btn-primary${large ? " lp-btn-lg" : ""}`}>
      Officer sign in
    </Link>
  );
}

/** What an officer sees for one case: shown in the hero instead of a stock picture. */
function SampleCase() {
  return (
    <div className="lp-node lp-agent" style={{ maxWidth: 420, width: "100%" }}>
      <span className="lp-tag a">Ready for review</span>
      <div className="lp-lab">Case HS-2026-000142 · sample</div>
      <h3>No helmet · pillion rider</h3>
      <div className="lp-list">
        <Row icon={Camera} note="Ranchi Zone 1 · 10:42 IST">Roadside camera DEMO-RNC-Z1-01</Row>
        <Row icon={ScanSearch} note="Black Hero Splendor Plus · matches the record">Plate JH01XX0001</Row>
        <Row icon={Users} note="Rider wearing one, pillion not">2 riders, 1 helmet</Row>
      </div>
      <div className="lp-chips">
        <span className="lp-chip on">Approve</span>
        <span className="lp-chip">Reject with a reason</span>
        <span className="lp-chip">Ask for more evidence</span>
      </div>
      <div className="lp-code">
        approve → <em>officer, badge and time on the challan</em> · every view on record
      </div>
    </div>
  );
}

export function Landing() {
  return (
    <div className={`lp ${display.variable} ${body.variable}`}>
      <Net />

      <header className="lp-header">
        <div className="lp-wrap">
          <Link href="/" className="lp-brand" aria-label={`${PRODUCT_NAME} home`}>
            <Mark size={46} />
            <span>
              <span className="lp-wordmark">
                {PRODUCT_NAME === "HarSadak" ? (
                  <>
                    Har<b>Sadak</b>
                  </>
                ) : (
                  PRODUCT_NAME
                )}
              </span>
              <span className="lp-tagline" style={{ display: "block" }}>
                हर सड़क<i>|</i>Every road<i>|</i>Every rider
              </span>
            </span>
          </Link>
          <nav className="lp-nav">
            <a href="#how">How it works</a>
            <a href="#protects">Safeguards</a>
            <a href="#catches">What it catches</a>
            <a href="#moving">Every road</a>
            <a href="#trust">Data security</a>
          </nav>
          <div className="lp-actions">
            <Link href="/report" className="lp-btn lp-btn-ghost">Report a violation</Link>
            <SignIn />
          </div>
        </div>
      </header>

      <main>
        <section className="lp-hero">
          <div className="lp-wrap">
            <div>
              <p className="lp-eyebrow lp-rise">Road safety enforcement for state governments</p>
              <h1 className="lp-h1 lp-rise lp-d1">
                Road rules on <b>every road</b>, not only at cameras
              </h1>
              <p className="lp-lead lp-rise lp-d2">
                Riders follow the rules where they expect to be caught. This system finds helmetless and triple
                riding, wrong-side driving, red-light jumping and illegal parking on fixed cameras, patrol vehicles
                and citizens&rsquo; phones, and puts every case in front of an officer.
              </p>
              <div className="lp-pills lp-rise lp-d3">
                <span><i />No helmet</span>
                <span><i />Triple riding</span>
                <span><i />Wrong side</span>
                <span><i />Red light</span>
                <span><i />No parking</span>
              </div>
              <div className="lp-hero-cta lp-rise lp-d3">
                <SignIn large />
                <Link href="/report" className="lp-btn lp-btn-ghost lp-btn-lg">Report a violation</Link>
              </div>
              <div className="lp-trust lp-rise lp-d4">
                <UserCheck size={18} />
                An officer approves every challan. The system never issues one on its own.
              </div>
            </div>
            <div className="lp-head lp-rise lp-d2" style={{ justifyContent: "flex-end" }}>
              <SampleCase />
            </div>
          </div>
        </section>

        <section className="lp-section" id="how">
          <div className="lp-wrap">
            <p className="lp-eyebrow">How it works</p>
            <h2 className="lp-h2">
              Cameras see it. The system builds the case. <b>An officer decides.</b>
            </h2>
            <div className="lp-flow">
              <Wire cls="one" color="#5ce1ff" />
              <Wire cls="two" color="#35d39a" />

              <div className="lp-node">
                <span className="lp-tag g">Any approved device</span>
                <div className="lp-lab" style={{ marginTop: 6 }}>1 · Video in</div>
                <div className="lp-list">
                  <Row icon={Video}>Fixed and Smart City cameras</Row>
                  <Row icon={Camera}>Police-vehicle and bus dashcams</Row>
                  <Row icon={Smartphone} note="warnings; challans only if the state allows">Citizen reports</Row>
                </div>
                <p>Each device is registered with its CMVR Rule 167A approval.</p>
              </div>

              <div className="lp-node lp-agent">
                <span className="lp-tag">Case built</span>
                <div className="lp-lab">2 · The system prepares the case</div>
                <h3>Evidence an officer can check in thirty seconds</h3>
                <div className="lp-steps">
                  <div className="lp-step"><b>1</b><div>Finds <span>· riders, helmets, direction of travel</span></div></div>
                  <div className="lp-step"><b>2</b><div>Reads <span>· the plate, checked against the registration record</span></div></div>
                  <div className="lp-step"><b>3</b><div>Protects <span>· blurs faces, fingerprints every file</span></div></div>
                  <div className="lp-step"><b>4</b><div>Prepares <span>· the challan and the Section 63 certificate draft</span></div></div>
                </div>
                <div className="lp-code">
                  every file → <em>its SHA-256</em> · checked each time it is opened
                </div>
              </div>

              <div className="lp-node lp-green">
                <span className="lp-tag g">Officer in control</span>
                <div className="lp-lab" style={{ marginTop: 6 }}>3 · An officer decides</div>
                <div className="lp-list">
                  <Row icon={ClipboardCheck} note="under their own name and badge">Approve, reject or ask for more</Row>
                  <Row icon={KeyRound} note="state, district or zone">Only cases in their area</Row>
                  <Row icon={FileCheck} note="detections, views, decisions">Everything on record</Row>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="lp-section" id="protects">
          <div className="lp-wrap">
            <p className="lp-eyebrow">How it protects citizens</p>
            <h2 className="lp-h2">
              Every challan passes <b>through an officer</b>
            </h2>
            <div className="lp-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))" }}>
              {STEPS.map(([title, text], i) => (
                <div key={title} className="lp-node">
                  <div className="lp-lab">{i + 1} · {title}</div>
                  <p>{text}</p>
                </div>
              ))}
            </div>
            <div className="lp-tiles">
              {SAFEGUARDS.map(([title, text]) => (
                <div key={title} className="lp-tile">
                  <h3>{title}</h3>
                  <p>{text}</p>
                </div>
              ))}
            </div>
            <p className="lp-sub" style={{ marginTop: 28 }}>
              Abroad, wrong tickets came from missing checks and skipped warning periods (New York, the Netherlands). These
              safeguards are designed to prevent that.
            </p>
          </div>
        </section>

        <section className="lp-section" id="catches">
          <div className="lp-wrap">
            <p className="lp-eyebrow">What it catches</p>
            <h2 className="lp-h2">
              The violations that kill riders, <b>seen on every road</b>
            </h2>
            <p className="lp-sub">
              Speeding stays with certified radar, as the law requires. These are visible on video and booked
              under the Motor Vehicles Act.
            </p>
            <div className="lp-grid">
              {CATCHES.map(({ name, tag, tone, dot, tagline, points, icon: Icon }) => (
                <article key={name} className="lp-node lp-product" style={{ ["--dot" as string]: dot }}>
                  <span className={`lp-tag ${tone}`}>{tag}</span>
                  <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                    <span className="lp-icon" style={{ color: dot }}>
                      <Icon size={21} />
                    </span>
                    <h3>{name}</h3>
                  </div>
                  <p style={{ color: "#fff", fontWeight: 600 }}>{tagline}</p>
                  <ul>
                    {points.map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                </article>
              ))}
            </div>
            <div className="lp-chips" style={{ marginTop: 28, alignItems: "center" }}>
              <span className="lp-lab" style={{ marginRight: 6 }}>Works with</span>
              {SOURCES.map((c) => (
                <span key={c} className="lp-chip">{c}</span>
              ))}
            </div>
          </div>
        </section>

        <section className="lp-section" id="moving">
          <div className="lp-wrap">
            <p className="lp-eyebrow">Enforcement that moves</p>
            <h2 className="lp-h2">
              Riders cannot tell <b>where the next camera is</b>
            </h2>
            <p className="lp-sub">
              Fixed cameras teach people where to behave. Patrol vehicles on a random plan and citizens&rsquo;
              reports put the same check on every road.
            </p>
            <div className="lp-tiles">
              {MOVING.map(({ icon: Icon, title, text }) => (
                <div key={title} className="lp-tile">
                  <span className="lp-icon">
                    <Icon size={18} />
                  </span>
                  <h3>{title}</h3>
                  <p>{text}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="lp-section" id="trust">
          <div className="lp-wrap">
            <p className="lp-eyebrow">Data security</p>
            <h2 className="lp-h2">
              Citizens’ data <b>stays with the state</b>
            </h2>
            <div className="lp-tiles">
              {TRUST.map(({ icon: Icon, title, text }) => (
                <div key={title} className="lp-tile">
                  <span className="lp-icon">
                    <Icon size={18} />
                  </span>
                  <h3>{title}</h3>
                  <p>{text}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="lp-section">
          <div className="lp-wrap">
            <div className="lp-node lp-agent lp-cta">
              <div>
                <h2>Officers: sign in to review cases.</h2>
                <p>Your account is set up by your department, for your area. Use the username and password you were given.</p>
              </div>
              <div className="lp-actions">
                <Link href="/guide" className="lp-btn lp-btn-ghost lp-btn-lg">
                  <BookOpen size={17} style={{ marginRight: 6, verticalAlign: "-3px" }} />
                  Guides / मार्गदर्शिका
                </Link>
                <SignIn large />
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="lp-footer">
        <div className="lp-wrap">
          <span className="lp-trust">
            <ShieldCheck size={18} />
            Every challan approved by a named officer.
          </span>
          <span>Phase 0 demonstration · no real challans are issued</span>
          <nav>
            <Link href="/report">Report a violation</Link>
            <Link href="/challan">Pay or appeal a challan</Link>
            <Link href="/dashboard">Public dashboard</Link>
            <Link href="/guide">Guides</Link>
            <Link href="/privacy">Privacy</Link>
            <Link href="/login">Sign in</Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
