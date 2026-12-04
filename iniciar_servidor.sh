#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if ! command -v python3 >/dev/null; then
  echo "Instala Python 3: sudo apt install python3 (Ubuntu/Debian)." >&2
  exit 1
fi
exec python3 servidor_compartido.py "$@"
