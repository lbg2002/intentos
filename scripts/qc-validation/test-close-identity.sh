#!/bin/sh
# Compiled unit test binary must be built beforehand. No user's D-Bus or
# desktop session, no host PID namespace, and no persistent test data.
set -eu
test "$#" -ge 1 && test "$#" -le 2 || { echo "Usage: $0 /absolute/path/to/intentosd-UNIT-TEST-BINARY [/absolute/path/to/e2e_wave3-TEST-BINARY]" >&2; exit 2; }
bin=$(realpath "$1")
e2e=$(realpath "${2:-$1}")
repo=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
exec bwrap --unshare-user --unshare-pid --unshare-net --unshare-ipc --new-session --die-with-parent \
 --ro-bind / / --proc /proc --dev /dev --tmpfs /tmp \
 --ro-bind "$repo" "$repo" --ro-bind "$bin" /tmp/qc-close-tests --ro-bind "$e2e" /tmp/qc-close-e2e \
 --clearenv --setenv PATH /usr/bin:/bin --setenv HOME /tmp \
 --setenv XDG_CONFIG_HOME /tmp/config --setenv XDG_DATA_HOME /tmp/data \
 --setenv XDG_STATE_HOME /tmp/state --setenv XDG_RUNTIME_DIR /tmp/run \
 --setenv QC_PRIVATE_PID_FIXTURE 1 --setenv QC_RUN_WAVE3 "$#" --chdir "$repo" -- /bin/sh -ec '
umask 077
test "$(cat /proc/1/comm)" = bwrap
/tmp/qc-close-tests dynamic_desktop_profiler_sodam_verified_close_and_custom_apps_store --test-threads=1
/tmp/qc-close-tests quick_chat_archive_is_readable_but_never_recalled_or_submitted --test-threads=1
if [ "$QC_RUN_WAVE3" = 2 ]; then /tmp/qc-close-e2e wave3_e2e_real_verified_process_close_sodam_tray_and_hung_escalation --test-threads=1; fi
'
