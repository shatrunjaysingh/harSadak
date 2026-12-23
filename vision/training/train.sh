#!/usr/bin/env bash
# Fine-tune the plate reader on officer-checked Indian plates, then score it.
#
#   training/train.sh data/            (data/ made by: python -m training.prepare <zip> data/)
#
# Needs, in a separate environment (never the cameras' one), installed by an operator who
# has approved the download (about 400 MB, 2 GB on disk), pinned in requirements-train.txt:
#   uv venv -p 3.11 training/.venv-train && VIRTUAL_ENV=training/.venv-train \
#     uv pip install -r training/requirements-train.txt
# Python 3.11: on an Intel Mac newer releases need ai-edge-litert, which has no build there
# for 3.12. TensorFlow is the Keras backend.
# And, from github.com/ankandrew/fast-plate-ocr releases, tag "arg-plates" (MIT), in
# vision/training/base/ (about 18 MB):
#   cct_s_v2_global_model_config.yaml   the model's architecture
#   cct_s_v2_global.keras               the published weights we fine-tune
# This script downloads nothing.
#
# Run it on the state's server or another machine the state controls: the crops show
# vehicle numbers. A GPU makes it hours instead of days; it also runs on CPU.
set -euo pipefail
cd "$(dirname "$0")/.."
DATA=${1:?give the folder made by training.prepare}
BASE=training/base
OUT=${OUT:-training/runs/$(date +%Y%m%d-%H%M)}
EPOCHS=${EPOCHS:-60}
BATCH=${BATCH:-64}
export KERAS_BACKEND=${KERAS_BACKEND:-tensorflow}
[ -x training/.venv-train/bin/fast-plate-ocr ] && export PATH="$PWD/training/.venv-train/bin:$PATH"

command -v fast-plate-ocr >/dev/null || { echo "fast-plate-ocr is not installed in this environment (see the top of this file)."; exit 1; }
for f in "$BASE/cct_s_v2_global_model_config.yaml" "$BASE/cct_s_v2_global.keras"; do
  [ -f "$f" ] || { echo "Missing $f (see the top of this file)."; exit 1; }
done
python - "$DATA" <<'PY'
import json, sys
s = json.load(open(f"{sys.argv[1]}/stats.json"))
print(f"{s['train']} training crops, {s['val']} to score on, {s['plates']} vehicles, {s['two_line']} two-line.")
if not s["enough"]:
    sys.exit("Too few crops to train on yet: see training/prepare.py ENOUGH.")
PY

mkdir -p "$OUT"
fast-plate-ocr train \
  --model-config-file "$BASE/cct_s_v2_global_model_config.yaml" \
  --plate-config-file training/india_plates.yaml \
  --annotations "$DATA/train.csv" \
  --val-annotations "$DATA/val.csv" \
  --weights-path "$BASE/cct_s_v2_global.keras" \
  --validate-dataset error \
  --epochs "$EPOCHS" --batch-size "$BATCH" \
  --output-dir "$OUT"

# The trainer writes OUT/<time>/best.keras (best on the scoring set) and last.keras.
BEST=$(ls -t "$OUT"/*/best.keras | head -1)
fast-plate-ocr export --model "$BEST" --plate-config-file training/india_plates.yaml --format onnx
ONNX=$(ls -t "$(dirname "$BEST")"/*.onnx | head -1)
cp "$ONNX" "$OUT/plate_reader_india.onnx"
# The reader's input settings, for pipeline/plates.py.
python - "$OUT/plate_reader_india.json" <<'PY'
import json, sys
json.dump({"img_width": 128, "img_height": 64, "image_color_mode": "rgb", "max_plate_slots": 10,
           "alphabet": "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_", "pad_char": "_", "output": "plate"},
          open(sys.argv[1], "w"), indent=2)
PY
echo "Scoring against the reader in use. Add --promote to replace it if it is better."
# Scored with the cameras' own environment, the way the cameras read.
.venv/bin/python -m training.evaluate "$DATA/val.csv" --candidate "$OUT/plate_reader_india.onnx"
