#!/bin/zsh
# The public server on macOS, run by the Mac itself (Accelerate is not there in a container) and shut in sandbox.sb.
# Installed as ROOT/{app,.venv,models,data,log}, this file at ROOT/app/miai/riichi/web/run.sh. ORIGIN: the page's address.
set -e
ROOT="${0:A:h:h:h:h:h}"
cd "$ROOT/app"
PYTHON="$("$ROOT/.venv/bin/python" -c 'import sys; print(sys.base_prefix)')"
export PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
exec /usr/bin/sandbox-exec -D HOMES=/Users -D ROOT="$ROOT" -D PYTHON="$PYTHON" -f miai/riichi/web/sandbox.sb \
  "$ROOT/.venv/bin/python" -m miai.riichi.web --data "$ROOT/data" --models "$ROOT/models" --port 8040 --majsoul "$ROOT/data/majsoul.sock" \
  --origin "${ORIGIN:?the address of the page}"
