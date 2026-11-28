#!/usr/bin/env bash
# OMNIS X — one-command start (macOS / Linux). Serves the prebuilt UI + API on http://localhost:8000
set -e
cd "$(dirname "$0")/backend"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
source .venv/bin/activate
pip install -q -r requirements.txt
pip install -q -r requirements-optional.txt || echo "WARNING: optional packages (QR/OCR) failed to install; continuing without them."
if [ ! -f ../frontend/dist/index.html ] && command -v npm >/dev/null; then (cd ../frontend && npm install && npm run build); fi
command -v tesseract >/dev/null || echo "NOTE: Tesseract OCR not found — image text extraction will be reported as unavailable (brew install tesseract / apt install tesseract-ocr)."
echo "OMNIS X → http://localhost:8000   (API docs: http://localhost:8000/api/docs)"
exec python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
