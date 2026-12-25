#!/bin/sh
# Native daemon/RPC, nested sandboxed fixture ZCode and loopback-only fixture HTTP.
# Bind no host HOME, account state, session bus, real CLI or network.
set -eu
repo=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
bin=$(realpath "${1:?pass built intentosd binary}")
exec bwrap --unshare-user --unshare-pid --unshare-ipc --unshare-net --new-session --die-with-parent \
  --clearenv --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/sbin /sbin \
  --symlink usr/lib /lib --symlink usr/lib64 /lib64 --ro-bind /etc /etc \
  --proc /proc --dev /dev --tmpfs /tmp --tmpfs /run --dir /home --dir /fixture \
  --ro-bind "$repo" /source --ro-bind "$bin" /bin-fixture/intentosd \
  --setenv PATH /usr/bin:/bin --setenv LANG C.UTF-8 --setenv HOME /fixture/home \
  --chdir /fixture -- /usr/bin/python3 /source/scripts/qc-validation/test-active-local-skill.py
