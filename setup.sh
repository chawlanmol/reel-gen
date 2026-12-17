#!/bin/sh
# One-time setup: a private Python env in .venv with everything reel-gen needs.
# Run again any time; it only installs what's missing.
set -e
cd "$(dirname "$0")"
command -v ffmpeg >/dev/null || { echo "Install ffmpeg first (brew install ffmpeg)"; exit 1; }
# 4K and true HDR colour need zscale: Homebrew's ffmpeg-full (keg-only; common.py finds it)
[ -x /opt/homebrew/opt/ffmpeg-full/bin/ffmpeg ] || [ -x /usr/local/opt/ffmpeg-full/bin/ffmpeg ] || \
  echo "For 4K reels with correct HDR colour: brew install ffmpeg-full (then brew upgrade ffmpeg)"
if command -v uv >/dev/null; then
  [ -d .venv ] || uv venv .venv --python 3.12
  uv pip install --python .venv/bin/python -r requirements.txt
else
  [ -d .venv ] || python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
# download the CLIP model once so the first reel doesn't wait for it
.venv/bin/python -c "import open_clip; open_clip.create_model_and_transforms('ViT-B-32', pretrained='laion2b_s34b_b79k')"
echo "reel-gen ready: use .venv/bin/python scripts/<script>.py"
