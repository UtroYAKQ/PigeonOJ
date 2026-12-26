#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
if ! command -v python3 >/dev/null 2>&1; then
  printf '%s\n' '请先安装 Python 3.9+（仅安装脚本使用）。' >&2
  exit 1
fi
if ! python3 -c 'import sys;sys.exit(sys.version_info < (3, 9))'; then
  printf '%s\n' '请先安装 Python 3.9+。' >&2
  exit 1
fi
exec python3 "$root/scripts/install_single.py" "$@"
