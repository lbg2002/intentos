#!/usr/bin/env bash
# Install only application assets. Existing databases, settings, hotkeys and extensions stay untouched.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec /usr/bin/python3 "$root/scripts/install-user.py" "$@"
