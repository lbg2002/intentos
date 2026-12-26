#!/bin/bash
set -euo pipefail
repo="$(realpath "${1:?exact checkout}")"; bin="$(realpath "${2:?actual intentosd binary}")"; run="$(realpath -m "${3:?new isolated evidence directory}")"
script="$(cd "$(dirname "$0")" && pwd)"
mkdir -m700 "$run";mkdir -m700 "$run"/{run,home}
mkdir -m700 "$run/home/allowed" "$run/home/allowed/cross-mount"
cp "$script/test-recent-history.py" "$run/harness.py"
cat > "$run/gfx" <<'GX'
#!/bin/bash
set -euo pipefail
export DBUS_SYSTEM_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME GSETTINGS_BACKEND=memory GDK_BACKEND=wayland NO_AT_BRIDGE=1 LIBGL_ALWAYS_SOFTWARE=1 GTK_USE_PORTAL=0 GSK_RENDERER=cairo GIO_USE_VFS=local WAYLAND_DISPLAY=qc-wl
dbus-update-activation-environment DBUS_SYSTEM_BUS_ADDRESS WAYLAND_DISPLAY GDK_BACKEND XDG_SESSION_TYPE XDG_CURRENT_DESKTOP
gnome-shell --headless --wayland --no-x11 --virtual-monitor=1280x800 --wayland-display=qc-wl > /fixture/gnome.log 2>&1 &
compositor=$!
trap 'kill "$compositor" 2>/dev/null || true;wait "$compositor" 2>/dev/null || true' EXIT
for n in $(seq 1 100);do [ -S "$XDG_RUNTIME_DIR/qc-wl" ] && break;kill -0 "$compositor" || break;sleep .1;done
sleep 3;kill -0 "$compositor"
"$@"
GX
chmod 700 "$run/gfx"
exec bwrap --unshare-net --unshare-pid --unshare-ipc --new-session --die-with-parent --clearenv --ro-bind /usr /usr --ro-bind /etc /etc --symlink usr/bin /bin --symlink usr/sbin /sbin --symlink usr/lib /lib --symlink usr/lib64 /lib64 --proc /proc --dev /dev --tmpfs /tmp --dir /home --ro-bind "$repo" /source --dir /binary --ro-bind "$bin" /binary/intentosd --bind "$run" /fixture --tmpfs /fixture/home/allowed/cross-mount --setenv HOME /fixture/home --setenv XDG_RUNTIME_DIR /fixture/run --setenv LANG C.UTF-8 --setenv PATH /usr/bin:/bin --setenv QC_RECENT_ISOLATED 1 --chdir /fixture dbus-run-session -- /fixture/gfx /usr/bin/python3 /fixture/harness.py
