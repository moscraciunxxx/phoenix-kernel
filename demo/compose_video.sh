#!/bin/zsh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BANK="$HOME/VoiceBank/vitalie-cervinschi"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:$PATH"
"$BANK/.venv/bin/python" "$ROOT/demo/compose_video.py"
