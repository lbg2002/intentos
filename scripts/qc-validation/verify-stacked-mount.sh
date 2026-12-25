#!/bin/bash
set -euo pipefail
repo="$(realpath "${1:?repo}")"; bin="$(realpath "${2:?exe}")"
script="$(cd "$(dirname "$0")" && pwd)"
report="$(bwrap --unshare-net --unshare-pid --unshare-ipc --new-session --die-with-parent --clearenv --ro-bind /usr /usr --ro-bind /etc /etc --symlink usr/bin /bin --symlink usr/sbin /sbin --symlink usr/lib /lib --symlink usr/lib64 /lib64 --proc /proc --dev /dev --tmpfs /tmp --tmpfs /tmp --tmpfs /qa-home --dir /tmp/qc-allow --tmpfs /tmp/qc-allow/cross --dir /qa-bin --ro-bind "$bin" /qa-bin/intentosd --ro-bind "$repo" /qa-source --ro-bind "$script/verify-stacked-mount.py" /fixture.py --setenv PATH /usr/bin:/bin --setenv HOME /qa-home --setenv XDG_RUNTIME_DIR /qa-home/run --setenv XDG_CONFIG_HOME /qa-home/.config --setenv XDG_DATA_HOME /qa-home/.local/share --setenv XDG_STATE_HOME /qa-home/.local/state --setenv XDG_CACHE_HOME /qa-home/.cache --setenv LANG C.UTF-8 --chdir /qa-home python3 /fixture.py)"
printf '%s\n' "$report"
if [[ "${3:-}" == "--known-broken" ]]; then
  python3 -c 'import sys,json; d=json.load(sys.stdin); assert not d["indexed_expected_local"] and d["indexed_files"]==0' <<< "$report"
else
  python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["indexed_expected_local"] and d["indexed_files"]==1' <<< "$report"
fi
