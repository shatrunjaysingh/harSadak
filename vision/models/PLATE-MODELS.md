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
