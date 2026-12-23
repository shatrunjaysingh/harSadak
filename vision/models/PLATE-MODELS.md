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

## Training our own reader (vision/training)

The cameras' plate reads are hidden until officers have checked them, and every checked
crop is kept with the plate the officer typed. Those crops are the training set: our
cameras, our roads, Indian one-line and two-line plates.

1. **Collect.** Administration downloads the set from `/api/v1/results/plate-dataset`
   (audited). It needs a few thousand checked crops: `prepare` says when there are enough
   (ENOUGH, 2000). Crops removed under the retention rules are left out.
2. **Prepare:** `python -m training.prepare plate-training-set.zip data/`. Keeps only
   plates that are valid as typed, one copy of each picture, and splits by vehicle so no
   vehicle is on both sides.
3. **Train:** `training/train.sh data/`. Fine-tunes the published reader
   (`cct_s_v2_global`, MIT) with `fast-plate-ocr train --weights-path`, using
   `training/india_plates.yaml`, which matches what the cameras feed the reader
   (128 x 64 RGB, 10 characters). Needs the separate environment pinned in
   `training/requirements-train.txt` (fast-plate-ocr 1.1.0 with TensorFlow 2.16.2,
   Python 3.11), plus the release's model config and weights in `training/base/`. The
   script downloads nothing. **Checked 23 Dec 2026 on this Intel Mac:** a practice run on
   1,500 drawn plates with a tiny model built from nothing trained for 40 rounds in 5.5
   minutes (characters right on the scoring set went 5% to 32%), exported to ONNX (input
   128 x 64 RGB uint8, output named "plate"), and `pipeline/plates.py` loaded and ran it.
   So the steps work. Then, from the published weights (`base/cct_s_v2_global.keras`, 17.7
MB, sha256 dc6db494…c2c8, fetched from the "arg-plates" release), one round on 400 drawn
plates already read 74% of characters right, against 5% from nothing: the weights load
into the Indian config, whose missing country head is simply not trained. The
   state's Linux server, or any machine the state controls with a GPU, is the place to
   train, because the crops show vehicle numbers.
4. **Score and promote:** `python -m training.evaluate data/val.csv --candidate
   runs/.../plate_reader_india.onnx --promote`. Replaces `plate_reader.onnx` only if
   the candidate is right on at least 2 points more of the held-out crops, is not worse
   on one-line or on two-line plates, and makes no more wrong-but-valid reads (the
   dangerous kind: another vehicle's number). The old model is kept beside it.
   A trained model may name its output or size its input differently: a
   `plate_reader.json` beside the model gives `pipeline/plates.py` its settings.

Promotion does not reset any camera's trust: the backend keeps measuring every camera's
reads against officers, and a camera whose reads get worse goes back to hidden by itself.

Not documented upstream, so checked on the first real run: the exact name of the
released `.keras` weights file, and whether weights with a region head load into a
model trained without regions (`plate_regions: null`). If they do not, set
`plate_regions: ["India"]` and add a `plate_region` column of `India` to the CSVs.
