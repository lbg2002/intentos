#!/usr/bin/env bash
# Build native Ubuntu/Debian package (`WP15`, §16.2).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VERSION="${1:-$(sed -n 's/^version = "\([0-9]*\.[0-9]*\.[0-9]*\)"$/\1/p' "$REPO_ROOT/Cargo.toml" | head -1)}"
ARCH="$(dpkg --print-architecture)"
[[ "$VERSION" =~ ^[0-9][a-zA-Z0-9.+:~-]*$ ]] || { echo "Invalid package version" >&2; exit 2; }
BINS="${CARGO_TARGET_DIR:-${REPO_ROOT}/target}/release"
OUT_DIR="${2:-${REPO_ROOT}/target/deb}"
mkdir -p "${OUT_DIR}"
PKG_DIR="$(mktemp -d "${OUT_DIR}/stage.XXXXXXXX")"
trap 'rm -rf -- "$PKG_DIR"' EXIT
# Identify the source checkout (not a claim that arbitrary prebuilt executables match).
source_id="unverified-source"
if command -v git >/dev/null 2>&1 &&
   [[ "$(git -C "${REPO_ROOT}" rev-parse --show-toplevel 2>/dev/null || true)" == "${REPO_ROOT}" ]] &&
   git -C "${REPO_ROOT}" ls-files --error-unmatch -- Cargo.toml desktop/gtk-fallback/intentos-launcher.py >/dev/null 2>&1; then
  if git -C "${REPO_ROOT}" diff --quiet HEAD --; then
    source_id="$(git -C "${REPO_ROOT}" rev-parse --verify HEAD)"
  else
    source_id="unverified-dirty-source"
  fi
fi
# A clean checkout is assembled only from tracked assets. An unrelated/ignored
# local file in a copied directory can never be stamped as coming from this SHA.
if [[ "$source_id" =~ ^[a-f0-9]{40}([a-f0-9]{24})?$ ]]; then
  tracked="${PKG_DIR}.tracked"
  mkdir -m 0700 "$tracked"
  trap 'rm -rf -- "$PKG_DIR" "$tracked"' EXIT
  git -C "${REPO_ROOT}" archive "$source_id" -- LICENSE README.md agent desktop docs modules packaging scripts skills | tar -x -C "$tracked"
  REPO_ROOT="$tracked"
fi
mkdir -p \
  "${PKG_DIR}/DEBIAN" \
  "${PKG_DIR}/usr/bin" \
  "${PKG_DIR}/usr/share/doc/intentos" \
  "${PKG_DIR}/usr/lib/intentos/intentos-agent/dist" \
  "${PKG_DIR}/usr/lib/systemd/user" \
  "${PKG_DIR}/usr/share/intentos/builtin-modules" \
  "${PKG_DIR}/usr/share/intentos/builtin-skills" \
  "${PKG_DIR}/usr/share/intentos/scripts" \
  "${PKG_DIR}/usr/share/intentos/desktop" \
  "${PKG_DIR}/usr/share/icons/hicolor/scalable/apps" \
  "${PKG_DIR}/usr/share/intentos/gnome-extension" \
  "${PKG_DIR}/usr/share/dbus-1/interfaces" \
  "${PKG_DIR}/usr/share/applications" \
  "${PKG_DIR}/etc/apparmor.d"
chmod 0755 "${PKG_DIR}" "${PKG_DIR}/DEBIAN"

cp "${BINS}/intentosd" "${PKG_DIR}/usr/bin/intentosd"
cp "${BINS}/intentosctl" "${PKG_DIR}/usr/bin/intentosctl"
if [[ -f "${REPO_ROOT}/scripts/intentos-quick-chat-migrate" ]]; then
  install -m 0755 "${REPO_ROOT}/scripts/intentos-quick-chat-migrate" "${PKG_DIR}/usr/bin/"
  install -m 0755 "${BINS}/intentos-import-redact" "${PKG_DIR}/usr/bin/"
fi
for part in gtk-fallback settings; do
  cp -a "${REPO_ROOT}/desktop/${part}" "${PKG_DIR}/usr/share/intentos/desktop/"
done
find "${PKG_DIR}/usr/share/intentos/desktop" -type d -name __pycache__ -prune -exec rm -rf -- {} +
cp "${REPO_ROOT}/scripts/intentos_asr_runner.py" "${PKG_DIR}/usr/share/intentos/scripts/"
install -m 644 "${REPO_ROOT}/docs/tasks/quick-chat/examples/ring.svg" "${PKG_DIR}/usr/share/icons/hicolor/scalable/apps/org.intentos.Launcher.svg"
printf '%s\n' '#!/bin/sh' 'exec /usr/bin/python3 /usr/share/intentos/desktop/gtk-fallback/intentos-launcher.py "$@"' > "${PKG_DIR}/usr/bin/intentos-launcher"
printf '%s\n' '#!/bin/sh' 'exec /usr/bin/python3 /usr/share/intentos/desktop/settings/intentos-settings.py "$@"' > "${PKG_DIR}/usr/bin/intentos-settings"
chmod 0755 \
  "${PKG_DIR}/usr/bin/intentosd" \
  "${PKG_DIR}/usr/bin/intentosctl" \
  "${PKG_DIR}/usr/bin/intentos-launcher" \
  "${PKG_DIR}/usr/bin/intentos-settings"

cp -r "${REPO_ROOT}/modules/builtin/"* "${PKG_DIR}/usr/share/intentos/builtin-modules/"
cp -r "${REPO_ROOT}/skills/builtin/"* "${PKG_DIR}/usr/share/intentos/builtin-skills/"
cp "${REPO_ROOT}/agent/pi-adapter/dist/worker.js" "${PKG_DIR}/usr/lib/intentos/intentos-agent/dist/worker.js"
cp -r "${REPO_ROOT}/desktop/gnome-extension/"* "${PKG_DIR}/usr/share/intentos/gnome-extension/"
cp "${REPO_ROOT}/desktop/dbus/org.intentos.Core1.xml" "${PKG_DIR}/usr/share/dbus-1/interfaces/org.intentos.Core1.xml"
cp "${REPO_ROOT}/desktop/gtk-fallback/org.intentos.Launcher.desktop" "${PKG_DIR}/usr/share/applications/"
cp "${REPO_ROOT}/desktop/settings/org.intentos.Settings.desktop" "${PKG_DIR}/usr/share/applications/"
sed 's|%h/.local/bin/intentosd|/usr/bin/intentosd --repo-root /usr/share/intentos|' "${REPO_ROOT}/packaging/systemd/intentosd.service" > "${PKG_DIR}/usr/lib/systemd/user/intentosd.service"
sed -i 's/^Icon=system-search$/Icon=org.intentos.Launcher/' "${PKG_DIR}/usr/share/applications/org.intentos.Launcher.desktop"
cp "${REPO_ROOT}/packaging/apparmor/intentos-sandbox" "${PKG_DIR}/etc/apparmor.d/intentos-sandbox"

printf '%s\n' "$source_id" > "${PKG_DIR}/usr/share/doc/intentos/SOURCE_COMMIT"
install -m 0644 "${REPO_ROOT}/LICENSE" "${PKG_DIR}/usr/share/doc/intentos/copyright"
install -m 0644 "${REPO_ROOT}/README.md" "${PKG_DIR}/usr/share/doc/intentos/README.md"
install -m 0644 "${REPO_ROOT}/docs/validation/quick-chat/qa-install.md" "${PKG_DIR}/usr/share/doc/intentos/installation-and-rollback.md"
install -m 0644 "${REPO_ROOT}/docs/tasks/quick-chat/ACCEPTANCE.md" "${PKG_DIR}/usr/share/doc/intentos/acceptance-and-limits.md"
if [[ -d "${REPO_ROOT}/docs/validation/quick-chat" ]]; then
  mkdir -p "${PKG_DIR}/usr/share/doc/intentos/quick-chat"
  cp -a "${REPO_ROOT}/docs/validation/quick-chat/." "${PKG_DIR}/usr/share/doc/intentos/quick-chat/"
fi

if [[ -f "${REPO_ROOT}/docs/tasks/private-assistant/GETTING-STARTED.md" ]]; then
  install -m 0644 "${REPO_ROOT}/docs/tasks/private-assistant/GETTING-STARTED.md" "${PKG_DIR}/usr/share/doc/intentos/private-assistant-guide.md"
  install -m 0644 "${REPO_ROOT}/docs/tasks/private-assistant/EXPLICIT-FIELDS.md" "${PKG_DIR}/usr/share/doc/intentos/EXPLICIT-FIELDS.md"
fi

if [[ -d "${REPO_ROOT}/docs/validation/private-assistant" ]]; then
  mkdir -p "${PKG_DIR}/usr/share/doc/intentos/private-assistant"
  cp -a "${REPO_ROOT}/docs/validation/private-assistant/." "${PKG_DIR}/usr/share/doc/intentos/private-assistant/"
fi

cat > "${PKG_DIR}/DEBIAN/control" <<EOF
Package: intentos
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Maintainer: IntentOS Contributors <maintainers@intentos.org>
Depends: python3, python3-gi, gir1.2-gtk-4.0, libsqlite3-0, libssl3 | libssl3t64, libc6
Recommends: bubblewrap, pipewire-bin | wireplumber, xdg-utils, nodejs
Description: Intent-driven intelligent desktop shell and capability runtime for Ubuntu
 IntentOS provides an independent GTK quick-entry interface, a local Rust core,
 capability policies, optional desktop integrations and recoverable tasks.
 See packaged acceptance notes for supported and unverified environments.
EOF

cat > "${PKG_DIR}/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ -x /sbin/apparmor_parser ] && [ -f /etc/apparmor.d/intentos-sandbox ]; then
    /sbin/apparmor_parser -r /etc/apparmor.d/intentos-sandbox >/dev/null 2>&1 || true
fi
echo "IntentOS installed. Enable user service with: systemctl --user enable --now intentosd.service"
exit 0
EOF
chmod 0755 "${PKG_DIR}/DEBIAN/postinst"

mkdir -p "${OUT_DIR}"
DEB_PATH="${OUT_DIR}/intentos_${VERSION}_${ARCH}.deb"
find "${PKG_DIR}" \( -type d -o -type f \) -perm /022 -exec chmod go-w {} +
dpkg-deb -Zxz -z3 --threads-max=2 --root-owner-group --build "${PKG_DIR}" "${PKG_DIR}.deb"
mv -f -- "${PKG_DIR}.deb" "${DEB_PATH}"
echo "Built Debian package: ${DEB_PATH}"
