#!/bin/sh
set -eu

HERE="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
ROOT="$(CDPATH= cd -- "$HERE/../.." && pwd)"

# One reusable environment can serve every extracted Youlina Portable release.
# YOULINA_VENV may override the default location when desired.
DATA_HOME="${XDG_DATA_HOME:-${HOME}/.local/share}"
PERSISTENT_VENV="${YOULINA_VENV:-${DATA_HOME}/brunonlinespace/youlina/venv}"
PERSISTENT_PYTHON="${PERSISTENT_VENV}/bin/python"
LOCAL_PYTHON="${ROOT}/.venv/bin/python"

if [ -x "$PERSISTENT_PYTHON" ]; then
    PYTHON="$PERSISTENT_PYTHON"
elif [ -x "$LOCAL_PYTHON" ]; then
    PYTHON="$LOCAL_PYTHON"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON="$(command -v python3)"
else
    printf '%s\n' 'Youlina requires Python 3.' >&2
    exit 127
fi

# A clear preflight message is preferable to raw yt-dlp warnings when Portable
# accidentally starts under an environment missing the runtime dependencies.
if ! "$PYTHON" -c 'import PyQt6, yt_dlp, yt_dlp_ejs' >/dev/null 2>&1; then
    cat >&2 <<EOF
Youlina Portable dependencies are incomplete for:
  $PYTHON

Recommended reusable environment:
  python3 -m venv "$PERSISTENT_VENV"
  "$PERSISTENT_PYTHON" -m pip install --upgrade pip
  "$PERSISTENT_PYTHON" -m pip install -r "$ROOT/youlina/requirements.txt"

Youlina will still start with the selected Python so its normal diagnostics can
explain any remaining host requirements such as a JavaScript runtime or ffmpeg.
EOF
fi

exec "$PYTHON" "$ROOT/main.py" "$@"
