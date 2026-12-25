#!/bin/sh
# Read-only discovery in a new private HOME and without network, credentials or model calls.
set -eu
repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
node=$(readlink -f "$(command -v node)")
bundle=/opt/ZCode/resources/glm/zcode.cjs
skill="$repo/skills/builtin/intentos-local-context/SKILL.md"
test -f "$bundle" && test -f "$skill"
sha256sum "$bundle" "$skill"
exec bwrap --unshare-user --unshare-pid --unshare-net --unshare-ipc --new-session --die-with-parent \
 --ro-bind / / --tmpfs "$HOME" --tmpfs /run/user --proc /proc --dev /dev --tmpfs /tmp \
 --ro-bind "$node" /tmp/node \
 --ro-bind "$skill" /tmp/project/.zcode/skills/intentos-local-context/SKILL.md \
 --clearenv --setenv PATH /usr/bin:/bin --setenv HOME /tmp/home \
 --setenv XDG_RUNTIME_DIR /tmp/run --setenv XDG_CONFIG_HOME /tmp/config --setenv XDG_DATA_HOME /tmp/data \
 --setenv XDG_CACHE_HOME /tmp/cache --chdir /tmp/project -- /bin/sh -ec '
mkdir -m700 /tmp/home /tmp/run /tmp/config /tmp/data /tmp/cache
# The CLI bundle may look for adjacent embedded resources. For the installed
# distro bundle use the original absolute path, whose directory is read-only.
run() { timeout 15 /tmp/node /opt/ZCode/resources/glm/zcode.cjs "$@"; }
run --version
run --help >/tmp/help
grep -q -- "--memory-bench" /tmp/help
run skills list --cwd /tmp/project --json >/tmp/list
/usr/bin/python3 -c '"'"'import json;x=json.load(open("/tmp/list")); s=[v for v in x["skills"] if v["name"]=="intentos-local-context"]; assert len(s)==1;print(json.dumps({"total_discovered":x["totalDiscovered"],"diagnostics":len(x["diagnostics"]),"skill":s[0]["name"],"scope":s[0].get("scope"),"source":s[0].get("source")},ensure_ascii=False))'"'"'
'
