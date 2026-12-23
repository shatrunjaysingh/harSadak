"""The challan PDF: offence, vehicle, place and time, evidence, the approving officer,
and a draft Section 63 (Bharatiya Sakshya Adhiniyam 2023) certificate.

While demo_mode is on (all of Phase 0) every page is marked as a demonstration document.
The certificate is a DRAFT for the state's legal department; its structure follows the
Schedule to the BSA (Part A by the person in charge of the device, Part B by an expert)
and it is not legal advice.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from app.config import settings
from app.core.offences import Offence

IST = ZoneInfo("Asia/Kolkata")
W, H = A4
M = 18 * mm


def ist(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(IST).strftime("%d %b %Y, %H:%M:%S IST")


class _Doc:
    def __init__(self, demo: bool) -> None:
        self.buf = io.BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=A4)
        self.c.setTitle("e-Challan")
        self.demo = demo
        self.y = H - M
        self._marks()

    def _marks(self) -> None:
        if not self.demo:
            return
        c = self.c
        c.saveState()
        c.setFillColor(colors.Color(0.8, 0.1, 0.1, alpha=0.12))
        c.setFont("Helvetica-Bold", 60)
        c.translate(W / 2, H / 2)
        c.rotate(35)
        c.drawCentredString(0, 0, "DEMO - NOT A CHALLAN")
        c.restoreState()
        c.setFillColor(colors.HexColor("#B42318"))
        c.setFont("Helvetica-Bold", 8.5)
        c.drawCentredString(W / 2, 10 * mm, f"Demonstration document from {settings.product_name} Phase 0. "
                            "Not issued, not served, no legal effect.")
        c.setFillColor(colors.black)

    def page(self) -> None:
        self.c.showPage()
        self.y = H - M
        self._marks()

    def _need(self, h: float) -> None:
        if self.y - h < 18 * mm:
            self.page()

    def heading(self, text: str, size: int = 12) -> None:
        self._need(size + 60)  # never leave a heading alone at the foot of a page
        self.c.setFont("Helvetica-Bold", size)
        self.c.drawString(M, self.y - size, text)
        self.y -= size + 8

    def line(self, text: str, size: float = 10, bold: bool = False, indent: float = 0) -> None:
        self._need(size + 4)
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        self.c.drawString(M + indent, self.y - size, text)
        self.y -= size + 4

    def para(self, text: str, size: float = 10) -> None:
        cur = ""
        for w in text.split():
            trial = f"{cur} {w}".strip()
            if stringWidth(trial, "Helvetica", size) > W - 2 * M:
                self.line(cur, size)
                cur = w
            else:
                cur = trial
        if cur:
            self.line(cur, size)

    def rows(self, items: list[tuple[str, str]], size: float = 10) -> None:
        width = W - 2 * M - 50 * mm
        for k, v in items:
            lines, cur = [], ""
            for word in str(v).split(" "):
                trial = f"{cur} {word}".strip()
                if cur and stringWidth(trial, "Helvetica", size) > width:
                    lines.append(cur)
                    cur = word
                else:
                    cur = trial
            lines.append(cur)
            self._need((size + 4) * len(lines))
            self.c.setFont("Helvetica-Bold", size)
            self.c.drawString(M, self.y - size, k)
            self.c.setFont("Helvetica", size)
            for ln in lines:
                self.c.drawString(M + 50 * mm, self.y - size, ln)
                self.y -= size + 4

    def flow(self, para, space_before: float = 0) -> None:
        """A Paragraph (wrapped, and shaped for Indian scripts), moved to a new page if needed."""
        _, h = para.wrap(W - 2 * M, H)
        self._need(h + space_before)
        self.y -= space_before
        para.drawOn(self.c, M, self.y - h)
        self.y -= h + 3

    def gap(self, h: float = 6) -> None:
        self.y -= h

    def image(self, data: bytes, boxes: list[dict[str, Any]], max_h: float) -> None:
        img = Image.open(io.BytesIO(data))
        iw, ih = img.size
        s = min((W - 2 * M) / iw, max_h / ih)
        dw, dh = iw * s, ih * s
        self._need(dh + 6)
        x0, y0 = M, self.y - dh
        self.c.drawImage(ImageReader(img), x0, y0, dw, dh)
        self.c.setStrokeColor(colors.HexColor("#F2B705"))
        self.c.setLineWidth(1.5)
        for b in boxes:
            x1, y1, x2, y2 = b["box"]
            self.c.rect(x0 + x1 * s, y0 + (ih - y2) * s, (x2 - x1) * s, (y2 - y1) * s)
        self.c.setStrokeColor(colors.black)
        self.y = y0 - 6

    def done(self) -> bytes:
        self.c.save()
        return self.buf.getvalue()


def render(*, number: str, case_number: str, offence: Offence, plate: str, record: dict[str, Any],
           record_source: str, camera: dict[str, Any], observed_at: datetime, officer: dict[str, str],
           decided_at: datetime, frame: bytes, boxes: list[dict[str, Any]], evidence_hashes: list[str],
           demo: bool, where: dict[str, Any], map_png: bytes | None = None, map_note: str = "",
           when: dict[str, Any] | None = None, more_frames: list[tuple[bytes, list[dict[str, Any]], str]] | None = None,
           frame_caption: str = "", notice_facts: Any = None, notice_santali: bool = False) -> bytes:
    from app.services import frame_clock, location

    coords = location.text(where)
    if where.get("source") == "phone_gps":
        how = f"GPS of the {where['device']}, reading at {ist(datetime.fromisoformat(where['gps_at']))}"
        located_by = f"located by the GPS of the reporter's phone, reading at {ist(datetime.fromisoformat(where['gps_at']))}"
    elif where.get("source") == "device_gps":
        how = f"GPS of mobile device {where['device']}, reading at {ist(datetime.fromisoformat(where['gps_at']))}"
        located_by = f"located by the GPS of the device, reading at {ist(datetime.fromisoformat(where['gps_at']))}"
    else:
        how = f"Surveyed position of camera {where['device']}, surveyed {ist(datetime.fromisoformat(where['surveyed_at']))}"
        located_by = f"the surveyed position of the device, surveyed {ist(datetime.fromisoformat(where['surveyed_at']))}"
    d = _Doc(demo)
    d.heading("e-Challan" + (" (DEMO)" if demo else ""), 18)
    d.line(f"Challan no. {number}     Case no. {case_number}", 10, bold=True)
    d.line(f"Generated {ist(datetime.now(UTC))}", 9)
    d.gap()

    d.heading("Offence")
    d.rows([("Offence", offence.label), ("Booked under", offence.section),
            ("Fine", f"Rs {offence.fine_inr:,} (placeholder - confirm with state notification)")])
    d.para(offence.note, 9)
    d.gap()

    d.heading("Vehicle (registration record)")
    d.rows([
        ("Registration no.", plate),
        ("Class / make / model", f"{record.get('class', '')} / {record.get('maker', '')} {record.get('model', '')}"),
        ("Colour", record.get("colour", "")),
        ("RTO", record.get("rto", "")),
        ("Registered owner", record.get("owner", "")),
        ("Record source", "Sample records (not VAHAN)" if record_source == "sample" else "VAHAN"),
    ])
    d.gap()

    d.heading("Where and when")
    time_source = frame_clock.text(when or {"status": "unknown"})
    d.rows([("Observed at", ist(observed_at)), ("Time source", time_source), ("Place", camera["place"]),
            ("Location (WGS 84)", coords), ("How it was located", how),
            *([("Road", where["road"])] if where.get("road") else []),
            *([("Direction", f"camera facing {where['heading_deg']:.0f} degrees from north")]
              if where.get("source") == "camera_survey" and where.get("heading_deg") is not None else []),
            *([("Vehicle movement", f"{where['speed_kmh']:.0f} km/h, heading {where['heading_deg']:.0f} degrees")]
              if where.get("source") == "device_gps" and where.get("speed_kmh") is not None
              and where.get("heading_deg") is not None else []),
            *([("Source", "A citizen's recording, made in the official app"),
               ("Allowed by", camera.get("device_approval_ref") or "[state notification]")]
              if camera.get("kind") == "citizen" else
              [("Camera / device", f"{camera['id']} ({camera['kind']})"),
               ("Device approval (Rule 167A)", camera.get("device_approval_ref") or "Not recorded - demo footage")])])
    if map_png:
        d.gap(4)
        d.image(map_png, [], 78 * mm)
        arrow = {"camera_survey": "Arrow: the way the camera faces. ", "device_gps": "Arrow: the vehicle's heading. "}
        d.line(f"Red dot: the location above; circle: its accuracy. "
               f"{arrow.get(where['source'], '') if where.get('heading_deg') is not None else ''}{map_note}", 8)
        d.line("The map is for orientation only. The coordinates above are the record.", 8)
    d.gap()

    d._need(85 * mm + 30)  # keep the heading with its picture
    d.heading("Evidence")
    d.image(frame, boxes, 85 * mm)
    if frame_caption:
        d.line(frame_caption, 8, bold=True)
    for jpeg, bxs, caption in more_frames or []:
        d._need(85 * mm + 20)
        d.gap(4)
        d.image(jpeg, bxs, 85 * mm)
        d.line(caption, 8, bold=True)
    d.line("Faces are blurred." + ("" if camera.get("kind") == "citizen" else " Boxes show what the system detected."), 8)
    d.line("SHA-256 of the evidence files the officer reviewed:", 8, bold=True)
    for h in evidence_hashes:
        d.line(h, 7, indent=4)
    d.gap()

    d.heading("Approved by")
    d.rows([("Officer", f"{officer['full_name']}, {officer['designation']}"), ("Badge no.", officer["badge_no"]),
            ("Approved at", ist(decided_at))])
    citizen = camera.get("kind") == "citizen"
    if citizen:
        d.para("The violation was recorded by a member of the public in the official app, checked by one officer "
               "and approved by the different officer named above. The person who reported is not named here. "
               f"Challans from citizen reports are allowed by {camera.get('device_approval_ref') or '[notification]'}.", 9)
    else:
        d.para("The violation was detected by an automated system and reviewed by the officer named above, "
               "who approved this challan. The system does not issue challans on its own.", 9)

    if notice_facts is not None:
        from app.services import notice

        d.page()
        for kind, para in notice.paragraphs(notice_facts, with_santali=notice_santali):
            d.flow(para, 6 if kind == "heading" else 0)

    d.page()
    d.heading("DRAFT - Certificate under Section 63, Bharatiya Sakshya Adhiniyam 2023", 13)
    d.para("For review by the state's legal department before use. Structure follows the Schedule to the Act.", 9)
    d.gap()
    if citizen:
        d.heading("Part A - by the officer receiving the records", 11)
        d.para(f"I, {officer['full_name']}, {officer['designation']} (badge {officer['badge_no']}), state that the "
               "electronic records listed below were received from a member of the public through the official app, "
               f"recorded at {coords} ({located_by}); that the app fingerprinted the recording on the phone when "
               "recording stopped and the fingerprint matched on receipt; and that the records were stored by the "
               "case management system, which identifies each file by its SHA-256 hash value, without alteration. "
               "[Legal department: decide whether the reporter's own certificate is also required.]", 10)
    else:
        d.heading("Part A - by the person in charge of the device", 11)
        d.para(f"I, {officer['full_name']}, {officer['designation']} (badge {officer['badge_no']}), state that the "
               f"electronic records listed below were produced by the device {camera['id']} at {camera['place']} "
               f"({coords}, {located_by}) in "
               "the ordinary course of its use for traffic enforcement; that the device was operating properly "
               "during the period of the records; and that the records were stored by the case management system, "
               "which identifies each file by its SHA-256 hash value, without alteration.", 10)
    d.gap(4)
    d.line("Electronic records (SHA-256):", 9, bold=True)
    for h in evidence_hashes:
        d.line(h, 7, indent=4)
    d.gap(4)
    d.rows([("Device", f"{camera['id']} - {camera['name']}"),
            ("Device approval", camera.get("device_approval_ref") or "[to be filled]"),
            ("Time of the records", f"{ist(observed_at)}. {time_source}."),
            ("Location of the records", f"{coords} ({ {'device_gps': 'device GPS', 'phone_gps': 'GPS of the reporter phone'}.get(where.get('source'), 'surveyed camera position')})")], 9)
    d.gap(12)
    d.line("Signature: ______________________     Date: ____________     Place: ____________")
    d.gap(14)
    d.heading("Part B - by an expert", 11)
    d.para("I, [name and designation of expert], have examined the records listed in Part A and state that "
           "their hash values computed by me match those stated above, and that [details of examination].", 10)
    d.gap(12)
    d.line("Signature: ______________________     Date: ____________     Place: ____________")
    return d.done()
