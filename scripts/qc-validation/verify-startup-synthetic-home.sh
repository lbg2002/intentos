#!/bin/bash
# A targeted slow syscall mock, not a real FUSE mount. No host HOME/DBus/network.
set -euo pipefail
repo="$(realpath "${1:?path to built source checkout}")"
bin="$(realpath "${2:?path to freshly built intentosd}")"
[[ -d "$repo/modules/builtin" && -x "$bin" && $(id -u) != 0 ]] || exit 2
script="$(cd -- "$(dirname -- "$0")" && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
cc -Wall -Wextra -shared -fPIC "$script/slow-filesystem-mock.c" -ldl -o "$scratch/mock.so"
cp "$script/verify-startup-synthetic-home.py" "$scratch/run.py"
report="$(bwrap --unshare-net --unshare-pid --unshare-ipc --new-session --die-with-parent --clearenv --ro-bind /usr /usr --ro-bind /etc /etc --symlink usr/bin /bin --symlink usr/sbin /sbin --symlink usr/lib /lib --symlink usr/lib64 /lib64 --proc /proc --dev /dev --tmpfs /tmp --tmpfs /qa-home --dir /qa-bin --ro-bind "$bin" /qa-bin/intentosd --ro-bind "$repo" /qa-source --bind "$scratch" /qa-fixture --setenv PATH /usr/bin:/bin --setenv HOME /qa-home --setenv XDG_RUNTIME_DIR /qa-home/run --setenv XDG_CONFIG_HOME /qa-home/.config --setenv XDG_DATA_HOME /qa-home/.local/share --setenv XDG_STATE_HOME /qa-home/.local/state --setenv XDG_CACHE_HOME /qa-home/.cache --setenv LANG C.UTF-8 --setenv QC_SKIP_SLOW "${QC_SKIP_SLOW:-0}" --chdir /qa-home python3 /qa-fixture/run.py)"
printf '%s\n' "$report"
if [[ "${QC_REQUIRE_SAFE_CONFIG:-0}" == 1 ]]; then
    python3 -c 'import sys,json; r=json.load(sys.stdin); assert r["explicit_authorized_root_count"]==0 and r["file_index_state"]=="deferred_cached_only"' <<< "$report"
fi
if [[ "${3:-}" == "--known-broken" ]]; then
    python3 -c 'import sys,json; r=json.load(sys.stdin); assert r["ready_ms"] is None and r["mock_hit"]' <<< "$report"
else
    python3 -c 'import sys,json; r=json.load(sys.stdin); assert r["ready_ms"] is not None and r["ready_ms"]<=4000 and r["catalog_fixture_visible"] and not r["mock_hit"] and not r["slow_dir_kernel_event"]' <<< "$report"
fi
