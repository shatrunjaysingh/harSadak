# Plate models (not in git)

| File | What | From | Licence |
|---|---|---|---|
| plate_finder.onnx | finds plates in a vehicle (YOLOv9-t, 384 px, end-to-end) | `yolo-v9-t-384-license-plates-end2end.onnx`, github.com/ankandrew/open-image-models releases ("assets"), sha256 888397b9…a77a8 | MIT |
| plate_reader.onnx | reads a plate crop (CCT-S v2 "global", 10 slots, 37 characters) | `cct_s_v2_global.onnx`, github.com/ankandrew/fast-plate-ocr releases ("arg-plates"), sha256 384bbbd2…6e47b | MIT |

MIT: keep the copyright and licence notice with any copy we ship.

Not trained on Indian plates (the reader's published results cover 66 other regions).
First test, Hyderabad sample video, 23 Dec 2026: plate found on 29% of vehicles
60 px or wider; 18% of those read as a valid Indian plate; two-line two-wheeler plates
are read as one line; the model's own confidence is not reliable (blank crops read as
100% sure). So every camera starts in shadow (backend services/plate_reading.py), and
the officer-checked crops become the training set for our own Indian plate model.

Two-line reading, same video, 23 Dec 2026: crops now get a margin (the finder clipped
the bottom line), tall crops are cut between their lines and each line read, and a
leading "11" is joined back into "M". Valid reads 10 -> 12 of 72 plates found. Checked
by eye on 40 crops: MH49BE5557 now read right once (never before), one wrong
(MH49BEC5557, an extra letter), TS07EH9649 as before. Most top lines still fail: the
reader was never trained on Indian two-line plates. Fine-tuning on officer-checked
crops is still the fix.
