"""The owner's notice on the challan: Hindi first, Santali only once written, English."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.services import notice

FACTS = notice.Facts(number="HS-DEMO-000042", plate="JH01AB1234", offence_en="Riding without a helmet",
                     offence_hi="बिना हेलमेट", section="Section 194D, MV Act 1988", fine_inr=1000,
                     observed_at=datetime(2026, 12, 22, 4, 40, tzinfo=UTC), place="Albert Ekka Chowk, Ranchi",
                     pay_url="https://echallan.parivahan.gov.in/", portal_url="https://example.test/challan")

needs_fonts = pytest.mark.skipif(bool(notice.missing()), reason="no Devanagari font on this machine")


def test_the_notice_says_what_happened_how_to_pay_and_how_to_appeal():
    hi, en = " ".join(notice.hindi(FACTS)), " ".join(notice.english(FACTS))
    for text in (hi, en):
        assert "JH01AB1234" in text and "HS-DEMO-000042" in text and "1,000" in text
        assert FACTS.pay_url in text and FACTS.portal_url in text
    assert "10:10" in en and "22 दिसंबर 2026, 10:10 बजे" in hi  # Indian time, not the server's
    assert "[" in hi and "[" in en  # the deadline stays a placeholder until the state sets it


def test_santali_is_left_out_until_written():
    assert notice.SANTALI == {} and notice.santali(FACTS) is None


@needs_fonts
def test_hindi_comes_first_then_english():
    paras = notice.paragraphs(FACTS, with_santali=True)
    heads = [p.text for kind, p in paras if kind == "heading"]
    assert heads == ["पंजीकृत वाहन स्वामी को सूचना", "Notice to the registered owner"]
    assert len(paras) == 12


@needs_fonts
def test_fonts_change_only_between_words():
    f = notice.fonts()
    if not f["olck"]:
        pytest.skip("no Ol Chiki font on this machine")
    m = notice.markup("ᱚᱞ: JH01AB1234 ᱚᱞ᱾", f["olck"], f["latin"])
    # The colon glued to an Ol Chiki word is split off with a space, never switched mid-word.
    assert m == (f'ᱚᱞ <font name="{f["latin"]}">:</font> <font name="{f["latin"]}">JH01AB1234</font> ᱚᱞ᱾')
    assert not notice.unprintable("ᱚᱞ JH01 ᱾", f["olck"], f["latin"])


@needs_fonts
def test_the_challan_pdf_carries_the_notice_page():
    import io

    from PIL import Image

    from app.core.offences import OFFENCES
    from app.services import challan_pdf

    buf = io.BytesIO()
    Image.new("RGB", (64, 36)).save(buf, "JPEG")
    t = FACTS.observed_at
    kw = dict(number=FACTS.number, case_number="C-1", offence=OFFENCES["no_helmet"], plate=FACTS.plate,
              record={}, record_source="sample", camera={"id": "C", "name": "C", "kind": "fixed", "place": FACTS.place},
              observed_at=t, officer={"full_name": "A", "designation": "SI", "badge_no": "1"}, decided_at=t,
              frame=buf.getvalue(), boxes=[], evidence_hashes=["ab" * 32], demo=True,
              where={"source": "camera_survey", "device": "C", "surveyed_at": t.isoformat(), "lat": 23.3, "lon": 85.3,
                     "accuracy_m": 5})
    without = challan_pdf.render(**kw)
    with_notice = challan_pdf.render(**kw, notice_facts=FACTS)
    import re

    pages = lambda pdf: len(re.findall(rb"/Type /Page[^s]", pdf))  # noqa: E731
    assert pages(with_notice) == pages(without) + 1
