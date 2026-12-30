#!/usr/bin/env bash
# FreeAI Radar — local daily run (no Capy credits, no LLM needed).
# Runs the pipeline once per day; safe to call from cron at 12:00 and at boot (catch-up).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DRIVE="${RADAR_DRIVE:-$HOME/.capy/drive/project-freeaidayli}"
TODAY="$(date +%F)"
LOG="$HOME/.capy/work/radar/local-run.log"
mkdir -p "$(dirname "$LOG")"
if ls "$DRIVE/reports/$TODAY"*.md >/dev/null 2>&1; then
  exit 0
fi
{
  echo "--- $(date -Is) starting local radar run"
  python3 "$ROOT/radar/pipeline.py" --drive "$DRIVE" --hours 32
} >>"$LOG" 2>&1
