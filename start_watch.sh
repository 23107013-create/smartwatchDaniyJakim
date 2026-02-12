#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY_PID=""

cleanup() {
  if [[ -n "${PY_PID}" ]] && kill -0 "${PY_PID}" 2>/dev/null; then
    kill "${PY_PID}" 2>/dev/null || true
    wait "${PY_PID}" 2>/dev/null || true
  fi
}

trap cleanup EXIT INT TERM

cd "${ROOT_DIR}/python_app"
python3 main.py &
PY_PID=$!

# Da tiempo a que el servidor TCP de BPM arranque.
sleep 2

cd "${ROOT_DIR}/java_heart"
mvn javafx:run
