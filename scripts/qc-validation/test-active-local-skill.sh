#!/bin/sh
# Native daemon/RPC, production-sandboxed fixture ZCode and loopback-only fixture HTTP.
# HTTP has a network namespace. CLI uses its real mandatory kernel sandbox rather
# than nesting two bwrap user namespaces (unsupported by some stock desktops).
set -eu
repo=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
bin=$(realpath "${1:?pass built intentosd binary}")
bwrap --unshare-user --unshare-pid --unshare-ipc --unshare-net --new-session --die-with-parent \
  --clearenv --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/sbin /sbin \
  --symlink usr/lib /lib --symlink usr/lib64 /lib64 --ro-bind /etc /etc \
  --proc /proc --dev /dev --tmpfs /tmp --tmpfs /run --dir /home --dir /fixture \
  --ro-bind "$repo" /source --ro-bind "$bin" /bin-fixture/intentosd \
  --setenv PATH /usr/bin:/bin --setenv LANG C.UTF-8 --setenv HOME /fixture/home \
  --setenv INTENTOS_SKILL_FIXTURE isolated --chdir /fixture -- \
  /usr/bin/python3 /source/scripts/qc-validation/test-active-local-skill.py openai /source /bin-fixture/intentosd

if [ "${2:-}" = --http-only ]; then
  echo "NOT APPLICABLE: external CLI intentionally disabled"
  exit 0
fi

# Test the real CLI host boundary in its native environment. Daemon and wrapper
# run with an empty environment, temp HOME/XDG/base/cwd, fixture-only discovery
# (include_system_paths=false), closed HTTP proxies, and no session bus.
# Never changes kernel settings, disables the CLI sandbox or runs a real model.
lab=$(mktemp -d -t intentos-skill-cli.XXXXXXXX)
trap 'rmdir "$lab" 2>/dev/null || true' EXIT
(cd "$lab" && env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME="$lab/home" \
 INTENTOS_SKILL_FIXTURE=native_cli HTTP_PROXY=http://127.0.0.1:1 HTTPS_PROXY=http://127.0.0.1:1 \
 ALL_PROXY=http://127.0.0.1:1 NO_PROXY=127.0.0.1,localhost \
 /usr/bin/python3 "$repo/scripts/qc-validation/test-active-local-skill.py" zcode "$repo" "$bin")
