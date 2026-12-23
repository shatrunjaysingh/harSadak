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


def test_a_split_letter_at_the_start_is_joined_and_costs_confidence():
    r = fix("11H49BE5557", 0.9)
    assert r.text == "MH49BE5557" and r.fixes == 1 and r.confidence < 0.9
    assert fix("MH49BE5557", 0.9).confidence > r.confidence
    assert fix("1149BE5557") is None  # "M4" is no state: never invented


def test_two_line_plate_is_cut_between_its_lines():
    import cv2
    import numpy as np

    from pipeline.plates import split_lines

    plate = np.full((100, 200, 3), 255, np.uint8)
    cv2.putText(plate, "MH49BE", (10, 38), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 3)
    cv2.putText(plate, "5557", (40, 88), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (0, 0, 0), 3)
    top, bottom = split_lines(plate)
    assert 35 <= top.shape[0] <= 70 and 35 <= bottom.shape[0] <= 70
    # the cut runs through white space, not through either line of letters
    cut_row = top.shape[0] - max(1, int(0.06 * 100))
    assert (plate[cut_row] < 128).mean() < 0.02
    assert split_lines(np.full((50, 200, 3), 255, np.uint8)) is None  # a one-line car plate
