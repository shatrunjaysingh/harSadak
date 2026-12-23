"""Indian plate rules: what an OCR read becomes, and how frames vote."""

from pipeline.plates import Read, fix, vote


def test_reads_become_valid_indian_plates():
    assert fix("JH01AB1234").text == "JH01AB1234"
    assert fix("JH 01 AB 1234").text == "JH01AB1234"
    # O/0, I/1, B/8 swapped by position, each swap costs confidence
    r = fix("JHO1A81234", 0.9)
    assert r.text == "JH01AB1234" and r.fixes == 2 and r.confidence < 0.9
    assert fix("DL3CAB1234").text == "DL3CAB1234"  # one-digit district
    assert fix("22BH1234AB").text == "22BH1234AB"  # Bharat series
    assert fix("JH01AB123").text == "JH01AB123"
    # not a state: never forced into one, and digits are never turned into a state code
    assert fix("XX01AB1234") is None
    assert fix("645E657") is None  # once became "GA5E657"
    assert fix("J401AB1234") is None
    assert fix("HELLO") is None and fix("") is None


def test_frames_vote():
    reads = [Read("JH01AB1234", 0.8), Read("JH01AB1234", 0.7), Read("JH01A81234", 0.4)]
    best, agreed, share = vote(reads)
    assert best.text == "JH01AB1234" and agreed == 2 and share > 0.7
    assert vote([]) is None
