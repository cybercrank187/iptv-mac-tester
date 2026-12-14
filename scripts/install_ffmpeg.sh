#!/usr/bin/env bash
set -euo pipefail

if command -v ffmpeg >/dev/null; then
  ffmpeg -version >/dev/null
  echo "ffmpeg ist bereits installiert."
elif ! sudo timeout 90s apt-get install -y --no-install-recommends \
  -o Acquire::Retries=0 -o Acquire::http::Timeout=10 -o Acquire::https::Timeout=10 ffmpeg; then
  echo "ffmpeg-Installation fehlgeschlagen; Paketlisten werden einmal aktualisiert."
  sudo timeout 60s apt-get update -o Acquire::Retries=0 -o Acquire::http::Timeout=10 -o Acquire::https::Timeout=10
  sudo timeout 90s apt-get install -y --no-install-recommends \
    -o Acquire::Retries=0 -o Acquire::http::Timeout=10 -o Acquire::https::Timeout=10 ffmpeg
fi

ffmpeg -version >/dev/null
