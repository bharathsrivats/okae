#!/usr/bin/env bash
# Mac copy of one edition: same code, model, settings and library as the box. Answers only; not speed.
#   bash scripts/sim_edition.sh a <library-archive.tar.zst> <out-dir> <set.json> [<set.json> ...]
# Environment: REPEATS (default 1), SIM_ROOT (default ~/okae-sim).
set -euo pipefail
ED="$1"; ARCHIVE="$2"; OUT="$3"; shift 3
REPO="$(cd "$(dirname "$0")/.." && pwd)"
SIM="${SIM_ROOT:-$HOME/okae-sim}"
APP="$SIM/repo-$ED"
PORT="${SIM_PORT:-3978}"
PY="$REPO/.venv/bin/python"
mkdir -p "$APP" "$OUT"

echo "== copy code"
( cd "$REPO" && git ls-files -co --exclude-standard -z | xargs -0 -I{} rsync -qR "{}" "$APP/" )
mkdir -p "$APP/data" && rsync -a "$REPO/data/models" "$APP/data/"

if [ ! -s "$SIM/library/data/chroma/chroma.sqlite3" ]; then
  echo "== unpack library"
  mkdir -p "$SIM/library"
  zstd -dc "$ARCHIVE" | tar -xf - -C "$SIM/library"
fi
ln -sfn "$SIM/library/data/chroma" "$APP/data/chroma"

# The edition's settings, minus the ones that only make sense on the box.
set -a
eval "$(python3 "$APP/scripts/edition.py" "$ED" \
  | grep -vE '^(OKAE_DB_KEY_FILE|OKAE_ALLOWED_ORIGINS|OKAE_IDLE_WORKER|OKAE_HIDE_FEATURES)=' \
  | sed -E "s/^([A-Z0-9_]+)=(.*)$/\1='\2'/")"
OKAE_IDLE_WORKER=0
ANONYMIZED_TELEMETRY=False
HF_HUB_OFFLINE=1
# One-off test arms: SIM_OVERRIDES="KEY=value KEY=value" (never the shipped profile).
for kv in ${SIM_OVERRIDES:-}; do export "$kv"; done
set +a

cd "$APP"
echo "== library count"
"$PY" - <<'PYEOF'
from app.services import rag
col, stamp, filled = rag._stored_library()
print("passages", col.count(), "stamp", stamp)
PYEOF
echo "== demo students"
"$PY" -c 'from app.models.database import init_db; init_db()'
"$PY" -m scripts.demo_seed >/dev/null 2>"$OUT/seed.err" || { tail -5 "$OUT/seed.err"; exit 1; }
{ date; git -C "$REPO" rev-parse HEAD; git -C "$REPO" status --short; ollama list | grep -F "$OLLAMA_MODEL"; env | grep -E '^(OKAE|OLLAMA|MAX_|RAG_|GENERATION)' | sort; } > "$OUT/profile-$ED.txt"

echo "== server"
# The box serves with gunicorn; the app's own threaded server gives the same answers one at a time.
"$PY" -c "from app.main import app; app.run(host='127.0.0.1', port=$PORT, threaded=True)" > "$OUT/server-$ED.log" 2>&1 &
SERVER=$!
trap 'kill "$SERVER" 2>/dev/null || true; sleep 2; kill -9 "$SERVER" 2>/dev/null || true' EXIT
for _ in $(seq 1 120); do curl -fs "http://127.0.0.1:$PORT/" >/dev/null 2>&1 && break; sleep 2; done
curl -fs "http://127.0.0.1:$PORT/" >/dev/null || { echo "Error: server did not start"; tail -20 "$OUT/server-$ED.log"; exit 1; }

if [ -n "${SLICE_MIN:-}" ]; then export BENCH_DEADLINE=$(( $(date +%s) + SLICE_MIN * 60 )); fi
for SET in "$@"; do
  NAME="$(basename "$SET" .json)"
  echo "== $NAME"
  "$PY" "$APP/scripts/bench_set.py" "$SET" "$OUT/$ED-$NAME.jsonl" --base "http://127.0.0.1:$PORT" --repeats "${REPEATS:-1}"
done
echo "== done"
