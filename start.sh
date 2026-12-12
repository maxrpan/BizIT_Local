#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
for py in python3.12 python3.13 python3.14 python3 python; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys; assert sys.version_info[:2] in ((3,12),(3,13),(3,14))' 2>/dev/null; then
    exec "$py" -m scripts.dev "$@"
  fi
done
printf '%s\n' 'Install Python 3.12, 3.13 or 3.14 first.' >&2
exit 1
