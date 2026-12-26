"""IntentOS user installer. A versioned payload plus owned entry points, without root."""
import argparse, fcntl, hashlib, json, os, re, shlex, shutil, subprocess, tempfile
from pathlib import Path

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def atomic_text(path, value, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(value.encode())
        tmp = Path(f.name)
    tmp.chmod(mode)
    os.replace(tmp, path)

def change_link(link, target):
    # Temp sibling is allocated inside a new directory; do not unlink arbitrary files.
    with tempfile.TemporaryDirectory(dir=link.parent) as temp:
        new = Path(temp) / "link"
        new.symlink_to(target)
        os.replace(new, link)

def verify_entry(path, digest):
    return path.is_file() and not path.is_symlink() and sha(path) == digest

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prebuilt", action="store_true")
    p.add_argument("--no-activate", action="store_true", help="stage only; no systemd commands")
    p.add_argument("--legacy-extension", action="store_true", help="also install optional legacy entry; never enables it")
    action = p.add_mutually_exclusive_group()
    action.add_argument("--rollback", action="store_true")
    action.add_argument("--uninstall", action="store_true")
    p.add_argument("--adopt-legacy", action="store_true", help="back up existing conflicting ordinary entry files before replacing them")
    p.add_argument("--update-from", type=Path, help="verified prebuilt payload for an in-place user update")
    a = p.parse_args()
    repo = Path(__file__).resolve().parents[1]
    home = Path.home()
    data = Path(os.environ.get("XDG_DATA_HOME", home / ".local/share"))
    conf = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
    root = data / "intentos-install"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid():
        p.error("unsafe install root")
    with (root / "install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cur, prev = root / "current", root / "previous"
        if a.update_from is not None:
            if not (a.prebuilt and a.no_activate) or any((a.uninstall, a.rollback, a.legacy_extension, a.adopt_legacy)):
                p.error("invalid update options")
            if not cur.is_symlink() or cur.resolve() != repo or not repo.is_relative_to((root / "revisions").resolve()):
                p.error("installed revision changed during update")
            repo = a.update_from.resolve(strict=True)
        manifest = root / "entries.json"
        owned = json.loads(manifest.read_text()) if manifest.exists() else {}
        if a.uninstall:
            if not a.no_activate and shutil.which("systemctl") and subprocess.run(["systemctl","--user","is-active","--quiet","intentosd.service"]).returncode == 0:
                p.error("stop the active IntentOS service explicitly before uninstall")
            for name, record in list(owned.items()):
                dest = Path(name)
                if not verify_entry(dest, record["sha"]):
                    print("Preserved changed or missing entry:", dest.name)
                    continue
                backup = record.get("backup")
                if backup:
                    old = root / "originals" / backup
                    if old.is_file() and sha(old) == backup:
                        shutil.copy2(old, dest)
                    else:
                        print("Backup unavailable; kept entry:", dest.name)
                        continue
                else:
                    dest.unlink()
                del owned[name]
            atomic_text(manifest, json.dumps(owned), 0o600)
            if not owned:
                for pointer in (cur,prev):
                    if pointer.is_symlink():
                        pointer.unlink()
                # No recursive removal of data, external settings, or old extension files.
            print("Owned entries removed/restored; retained data and payloads for recovery.")
            return
        if a.rollback:
            if not prev.is_symlink() or not prev.is_dir() or not cur.is_symlink():
                p.error("no verified previous payload for rollback")
            old, new = os.readlink(cur), os.readlink(prev)
            if Path(new).parent != Path("revisions") or Path(old).parent != Path("revisions"):
                p.error("unexpected revision link")
            change_link(cur, new)
            change_link(prev, old)
            print("Payload restored. Existing tasks keep their running version until a safe restart.")
            return
        bins = repo / "bin"
        if not (a.prebuilt or (os.environ.get("FORCE_BUILD") != "1" and all((bins / n).is_file() for n in ("intentosctl","intentosd")))):
            build_env=os.environ.copy()
            if not Path("/usr/include/openssl/ssl.h").is_file():
                roots = ([Path(os.environ["CONDA_PREFIX"])] if os.environ.get("CONDA_PREFIX") else []) + [home/"miniconda3",home/"anaconda3"]
                conda_lib = next((r/"lib" for r in roots if (r/"lib").is_dir()), None)
                if conda_lib:
                    build_env["RUSTFLAGS"] = build_env.get("RUSTFLAGS","") + f" -L {conda_lib} -C link-arg=-Wl,-rpath,{conda_lib}"
            subprocess.run(["cargo","build","--release","--locked","--workspace","--manifest-path",str(repo/"Cargo.toml")], cwd=repo, env=build_env,check=True)
            target = Path(os.environ.get("CARGO_TARGET_DIR", repo/"target"))
            bins = (repo/target if not target.is_absolute() else target)/"release"
        revisions = root/"revisions"
        revisions.mkdir(exist_ok=True)
        pay = Path(tempfile.mkdtemp(prefix="qc-", dir=revisions))
        # A failed staged payload is never the active revision. Retain it for diagnosis.
        (pay/"bin").mkdir(mode=0o755)
        (pay/"bin").chmod(0o755)  # migration helper rejects group/world-writable parents
        tools=["intentosctl","intentosd"]
        migrate_src=repo/"scripts/intentos-quick-chat-migrate"
        if migrate_src.is_file():
            tools.append("intentos-import-redact")
            shutil.copy2(migrate_src,pay/"bin"/migrate_src.name)
            (pay/"bin"/migrate_src.name).chmod(0o755)
        for n in tools:
            shutil.copy2(bins/n, pay/"bin"/n)
            (pay/"bin"/n).chmod(0o755)
        for rel in ("modules/builtin","skills/builtin","agent/pi-adapter","desktop/gtk-fallback","desktop/settings"):
            shutil.copytree(repo/rel,pay/rel,ignore=shutil.ignore_patterns("__pycache__", "*.pyc","node_modules"))
        # Keep exact build provenance with the versioned payload. A candidate is
        # never represented as an official release, but has a strict upgrade floor.
        release_meta = repo/"intentos-release.json"
        if release_meta.is_file():
            if release_meta.is_symlink() or release_meta.stat().st_size>4096:
                p.error("unsafe release identity")
            meta = json.loads(release_meta.read_text())
            arch = {"x86_64":"amd64","aarch64":"arm64"}.get(os.uname().machine)
            v=meta.get("version_base","")
            commit=meta.get("source_commit","")
            channel=meta.get("channel")
            if not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)",v) or not re.fullmatch("[a-f0-9]{40}",commit) or meta.get("arch")!=arch or channel not in ("candidate","release") or meta.get("version")!=(v if channel=="release" else f"{v}+qc.{commit[:12]}"):
                p.error("invalid release identity")
            atomic_text(pay/"intentos-release.json",json.dumps(meta),0o644)
        (pay/"scripts").mkdir()
        shutil.copy2(repo/"scripts/intentos_asr_runner.py",pay/"scripts")
        shutil.copy2(repo/"scripts/install-user.py",pay/"scripts")
        icons = ((repo/"docs/tasks/quick-chat/examples/ring.svg").read_text())
        bindir = home/".local/bin"
        quoted = shlex.quote(str(cur))
        paths = {}
        for n, cmd in {"intentosctl":f"{quoted}/bin/intentosctl",
                   "intentos-launcher":f"/usr/bin/python3 {quoted}/desktop/gtk-fallback/intentos-launcher.py",
                   "intentos-settings":f"/usr/bin/python3 {quoted}/desktop/settings/intentos-settings.py"}.items():
            paths[bindir/n]=(f'#!/bin/sh\nexec {cmd} "$@"\n',0o755)
        # An explicit --repo-root (e.g. a test fixture) still takes precedence.
        paths[bindir/"intentosd"]=(f'#!/bin/sh\nfor arg do case "$arg" in --repo-root|--repo-root=*) exec {quoted}/bin/intentosd "$@";; esac; done\nexec {quoted}/bin/intentosd --repo-root {quoted} "$@"\n',0o755)
        if migrate_src.is_file():
            for name in ("intentos-quick-chat-migrate","intentos-import-redact"):
                paths[bindir/name]=(f'#!/bin/sh\nexec {quoted}/bin/{name} "$@"\n',0o755)
        unit=(repo/"packaging/systemd/intentosd.service").read_text()
        paths[conf/"systemd/user/intentosd.service"]=(unit,0o644)
        for rel in ("desktop/gtk-fallback/org.intentos.Launcher.desktop","desktop/settings/org.intentos.Settings.desktop"):
            src=repo/rel
            paths[data/"applications"/src.name]=(src.read_text().replace("Icon=system-search","Icon=org.intentos.Launcher"),0o644)
        paths[data/"icons/hicolor/scalable/apps/org.intentos.Launcher.svg"]=(icons,0o644)
        if a.legacy_extension:
            ext = data/"gnome-shell/extensions/intent-shell@intentos.org"
            # Explicit opt-in never overwrites a locally installed or modified extension.
            if ext.exists() or ext.is_symlink():
                print("Existing extension preserved; upgrade separately.")
            else:
                shutil.copytree(repo/"desktop/gnome-extension",pay/"gnome-extension")
                # New extension installation deferred until all entry conflicts were checked.
        for dest in paths:
            if dest.is_symlink() or (dest.exists() and not dest.is_file()):
                p.error(f"unsupported entry type: {dest.name}")
            rec=owned.get(str(dest))
            if dest.exists() and not (rec and verify_entry(dest,rec["sha"])) and not a.adopt_legacy:
                p.error(f"existing/modified entry: {dest.name}; inspect, then use --adopt-legacy for a backup")
        for dest,(value,mode) in paths.items():
            rec=owned.get(str(dest),{})
            if dest.exists() and not (rec and verify_entry(dest,rec["sha"])):
                backup=sha(dest)
                (root/"originals").mkdir(exist_ok=True)
                shutil.copy2(dest, root/"originals"/backup)
                rec["backup"]=backup
            atomic_text(dest,value,mode)
            rec["sha"]=sha(dest)
            owned[str(dest)]=rec
            atomic_text(manifest,json.dumps(owned),0o600)
        if cur.is_symlink():
            change_link(prev,os.readlink(cur))
        change_link(cur,str(pay.relative_to(root)))
        if a.legacy_extension and (pay/"gnome-extension").is_dir():
            ext.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(pay/"gnome-extension",ext)
        # Enabling never restarts a running service or enables a GNOME extension.
        if not a.no_activate and shutil.which("systemctl") and subprocess.run(["systemctl","--user","show-environment"], stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode == 0:
            subprocess.run(["systemctl","--user","daemon-reload"],check=True)
            subprocess.run(["systemctl","--user","enable","--now","intentosd.service"],check=True)
        print("Installed independent launcher/settings. Legacy extension remains optional. No existing task restarted.")
if __name__ == "__main__":
    main()
