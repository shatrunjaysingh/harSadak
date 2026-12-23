"""The owner's notice on the challan PDF: Hindi first, then Santali (Ol Chiki) when it has
been written and checked, then English.

What it says: what was recorded, where and when; the fine; how to pay; how to see the
evidence and appeal; the deadline. Amounts and the deadline stay marked as placeholders
until the state's notification fixes them, as on the rest of the challan.

Indian scripts need their letters joined (क् + ष = क्ष). ReportLab does that with
uharfbuzz, through Paragraph(shaping=1); canvas.drawString does not. Fonts: Noto Sans
Devanagari and Noto Sans Ol Chiki (OFL), installed on the server from Ubuntu's
fonts-noto-core; on a Mac the system's own fonts are used for development only.
Latin text inside Hindi or Santali (plate, place, web address) is set in Noto Sans (Arial
on a Mac); the English section is plain Helvetica like the rest of the challan.

Santali: SANTALI below is empty until a Santali speaker writes it (or checks a machine
translation). Even then it prints only with NOTICE_SANTALI=true.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph

log = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")

# (path, index in a collection). First found wins.
_CANDIDATES = {
    "deva": [("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf", 0),
             ("/System/Library/Fonts/Supplemental/Devanagari Sangam MN.ttc", 0)],
    # Not the Mac's bold (index 1 of the same collection): its letters do not join. The
    # regular weight stands in there.
    "deva_bold": [("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf", 0),
                  ("/System/Library/Fonts/Supplemental/Devanagari Sangam MN.ttc", 0)],
    # Latin words inside Hindi or Santali lines: joining needs a real font file, not Helvetica.
    "latin": [("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", 0),
              ("/System/Library/Fonts/Supplemental/Arial.ttf", 0)],
    "olck": [("/usr/share/fonts/truetype/noto/NotoSansOlChiki-Regular.ttf", 0),
             ("/System/Library/Fonts/Supplemental/NotoSansOlChiki-Regular.ttf", 0)],
}
_NAMES = {"deva": "Notice-Deva", "deva_bold": "Notice-Deva-Bold", "latin": "Notice-Latin", "olck": "Notice-Olck"}
_registered: dict[str, str | None] = {}


def fonts() -> dict[str, str | None]:
    """Register the notice fonts once; the name of each, or None if this machine lacks it."""
    if not _registered:
        for key, options in _CANDIDATES.items():
            _registered[key] = None
            for path, index in options:
                if Path(path).exists():
                    try:
                        pdfmetrics.registerFont(TTFont(_NAMES[key], path, subfontIndex=index))
                        _registered[key] = _NAMES[key]
                        break
                    except Exception as e:  # noqa: BLE001 - noqa: BLE001 - a damaged or unsupported font file: try the next
                        log.warning("notice font %s unusable: %s", path, e)
    return dict(_registered)


def missing() -> list[str]:
    """For server health: the fonts the notice needs and cannot find."""
    f = fonts()
    return [k for k in ("deva", "deva_bold", "latin") if not f[k]] + (["olck"] if SANTALI and not f["olck"] else [])


@dataclass(frozen=True)
class Facts:
    number: str
    plate: str
    offence_en: str
    offence_hi: str
    section: str
    fine_inr: int
    observed_at: datetime
    place: str
    pay_url: str
    portal_url: str


_HI_MONTHS = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]


def _local(dt: datetime) -> datetime:
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).astimezone(IST)


def _date_en(dt: datetime) -> str:
    return _local(dt).strftime("%d %B %Y at %H:%M")


def _date_hi(dt: datetime) -> str:
    d = _local(dt)
    return f"{d.day} {_HI_MONTHS[d.month - 1]} {d.year}, {d:%H:%M} बजे"


def english(f: Facts) -> list[str]:
    return [
        (f"Vehicle {f.plate} was recorded on {_date_en(f.observed_at)} at {f.place}: {f.offence_en} "
        f"({f.section}). An officer reviewed the evidence and approved this challan, number {f.number}."),
        f"Fine: Rs {f.fine_inr:,} [placeholder: confirm with the state notification].",
        f"To pay: go to {f.pay_url} and enter the challan number.",
        (f"To see the evidence or to appeal: go to {f.portal_url} and enter the challan number and the vehicle "
        "number. You can appeal if it is not your vehicle, you had sold it before that date, it was stolen, "
        "there was no violation, or there was an emergency. A different officer decides the appeal."),
        "Pay or appeal within [number of days set by the state notification] of receiving this notice.",
    ]


def hindi(f: Facts) -> list[str]:
    return [
        (f"वाहन {f.plate} को {_date_hi(f.observed_at)} {f.place} पर यह उल्लंघन करते हुए दर्ज किया गया: "
        f"{f.offence_hi} ({f.section})। एक अधिकारी ने साक्ष्य की जाँच करके यह चालान, संख्या {f.number}, स्वीकृत किया।"),
        f"जुर्माना: {f.fine_inr:,} रुपये [अस्थायी राशि: राज्य की अधिसूचना से पुष्टि करें]।",
        f"भुगतान के लिए: {f.pay_url} पर जाएँ और चालान संख्या डालें।",
        (f"साक्ष्य देखने या अपील करने के लिए: {f.portal_url} पर जाएँ और चालान संख्या व वाहन संख्या डालें। "
        "आप अपील कर सकते हैं यदि वाहन आपका नहीं है, आप उसे उस तारीख़ से पहले बेच चुके थे, वह चोरी हो गया था, "
        "कोई उल्लंघन नहीं हुआ, या आपात स्थिति थी। अपील का निर्णय कोई दूसरा अधिकारी करेगा।"),
        "यह सूचना मिलने के [राज्य की अधिसूचना में तय दिन] के भीतर भुगतान या अपील करें।",
    ]


#: Santali in Ol Chiki: a heading and the same five paragraphs as english(), with the same
#: {placeholders} (plate, date, place, offence, section, number, fine, pay_url, portal_url).
#: Empty until written by a Santali speaker; see the module note.
SANTALI: dict[str, str] = {}
SANTALI_KEYS = ("heading", "p1", "p2", "p3", "p4", "p5")


def santali(f: Facts) -> list[str] | None:
    if any(not SANTALI.get(k) for k in SANTALI_KEYS):
        return None
    v = {"plate": f.plate, "date": _date_en(f.observed_at), "place": f.place, "offence": f.offence_en,
         "section": f.section, "number": f.number, "fine": f"{f.fine_inr:,}", "pay_url": f.pay_url,
         "portal_url": f.portal_url}
    return [SANTALI[k].format(**v) for k in SANTALI_KEYS[1:]]


def _has(font: str, ch: str) -> bool:
    return ch.isspace() or ord(ch) in pdfmetrics.getFont(font).face.charToGlyph


def markup(text: str, base_font: str, latin: str | None = None) -> str:
    """Paragraph markup with one font per word. ReportLab misplaces letters when the font
    changes inside a word of a joined line (a colon became "7"), and gets whole words right.
    So a word the script's font can print stays in it; a word it cannot (a plate, an
    address, in an Ol Chiki font without Latin letters) goes in the Latin font; and a word
    that mixes the two is split where the script changes, with a space."""
    if not latin:
        return escape(text)

    def piece(chunk: str) -> str:
        if all(_has(base_font, ch) for ch in chunk):
            return escape(chunk)
        runs, cur, cur_lat = [], "", None
        for ch in chunk:
            lat = not _has(base_font, ch)
            if cur and lat != cur_lat:
                runs.append((cur, cur_lat))
                cur = ""
            cur, cur_lat = cur + ch, lat
        runs.append((cur, cur_lat))
        return " ".join(f'<font name="{latin}">{escape(r)}</font>' if lat else escape(r) for r, lat in runs)

    return " ".join(piece(w) for w in text.split(" "))


def unprintable(text: str, base_font: str, latin: str) -> set[str]:
    """Characters neither font has: they would print as boxes (a test runs this on Santali)."""
    return {ch for ch in text if not _has(base_font, ch) and not _has(latin, ch)}


def paragraphs(f: Facts, *, with_santali: bool) -> list[tuple[str, Paragraph]]:
    """("heading"|"body", Paragraph) in print order. A language whose font is missing is left
    out with a line saying so, never printed as boxes."""
    fo = fonts()
    head = ParagraphStyle("nh", fontName="Helvetica-Bold", fontSize=11.5, leading=15)
    body = ParagraphStyle("nb", fontName="Helvetica", fontSize=9.5, leading=13.5)
    out: list[tuple[str, Paragraph]] = []

    def block(title: str, title_font: str | None, lines: list[str], font: str | None, size: float = 9.5,
              joined: bool = True) -> None:
        latin = fo["latin"] if joined else None
        if not font or not title_font or (joined and not latin):
            out.append(("body", Paragraph(escape(f"[{title}: not printed, the font is missing on this server]"), body)))
            return
        sh = int(joined)
        out.append(("heading", Paragraph(markup(title, title_font, latin),
                                         ParagraphStyle("h", parent=head, fontName=title_font, shaping=sh))))
        st = ParagraphStyle("b", parent=body, fontName=font, fontSize=size, leading=size * 1.55, shaping=sh)
        out.extend(("body", Paragraph(markup(t, font, latin), st)) for t in lines)

    block("पंजीकृत वाहन स्वामी को सूचना", fo["deva_bold"], hindi(f), fo["deva"], 10)
    if with_santali and (s := santali(f)):
        block(SANTALI["heading"], fo["olck"], s, fo["olck"], 10)
    block("Notice to the registered owner", "Helvetica-Bold", english(f), "Helvetica", joined=False)
    return out
