"""Run actual dpkg lifecycle inside an offline root-mapped user namespace (not host dpkg)."""
import os, subprocess, sys, tempfile
from pathlib import Path
if len(sys.argv)!=2 or os.geteuid()==0:
    sys.exit("Run as a non-root user: python3 verify-deb.py YOUR_OWN_INTENTOS_BUILD.deb")
deb=Path(sys.argv[1]).resolve()
if subprocess.check_output(["dpkg-deb","-f",deb,"Package"],text=True).strip()!="intentos":
    sys.exit("Expected a locally built IntentOS package")
temporary=tempfile.TemporaryDirectory(prefix="intentos-dpkg-")
root=Path(temporary.name)
image=root/"image";staging=root/"inventory";(image/"var/lib/dpkg/updates").mkdir(parents=True)
subprocess.run(["dpkg-deb","-x",deb,staging],check=True)
for d in staging.rglob("*"):
    if d.is_dir(): (image/d.relative_to(staging)).mkdir(parents=True,exist_ok=True)
for d in ("usr/sbin","tmp","run","var/log","var/lib/dpkg/info","var/lib/dpkg/parts","var/lib/dpkg/triggers","home/test","etc/fonts"):
    (image/d).mkdir(parents=True,exist_ok=True)
# Linux with merged-/usr; use this host's real system/runtime libraries read-only. Only project paths are writable.
def merge(host,virt):
    for child in host.iterdir():
        if child.name=="apparmor_parser" and virt==image/"usr/sbin":continue
        out=virt/child.name
        if not out.exists() and not out.is_symlink():out.symlink_to("/hostusr/"+str(child.relative_to("/usr")))
        elif out.is_dir() and child.is_dir() and not out.is_symlink():merge(child,out)
merge(Path("/usr"),image/"usr")
for name,dst in [("bin","usr/bin"),("sbin","usr/sbin"),("lib","usr/lib"),("lib64","usr/lib64")]:
    (image/name).symlink_to(dst)
# The named runtime packages really are installed and exposed via /hostusr. No mock 'Depends' passes.
records=[]
for name in ["python3","python3-gi","gir1.2-gtk-4.0","libsqlite3-0","libssl3t64","libssl3","libc6"]:
    r=subprocess.run(["dpkg-query","-s",name],capture_output=True,text=True)
    if r.returncode==0 and "\nStatus: install ok installed\n" in r.stdout:
        records.append(r.stdout.rstrip()+"\n")
(image/"var/lib/dpkg/status").write_text("\n".join(records)+"\n")
# Never mount host DBus, sys/kernel/security, signatures, home or dpkg database.
cmd=["bwrap","--unshare-user","--uid","0","--gid","0","--unshare-net","--unshare-pid","--unshare-ipc","--new-session","--die-with-parent","--clearenv","--bind",str(image),"/","--ro-bind","/usr","/hostusr","--proc","/proc","--dev","/dev","--ro-bind","/etc/passwd","/etc/passwd","--ro-bind","/etc/group","/etc/group","--ro-bind","/etc/ld.so.cache","/etc/ld.so.cache","--ro-bind","/etc/fonts","/etc/fonts","--ro-bind",str(deb),"/fixture.deb","--setenv","PATH","/usr/bin:/bin:/usr/sbin:/sbin","--setenv","HOME","/home/test","--setenv","LANG","C.UTF-8","--setenv","XDG_RUNTIME_DIR","/run","--chdir","/tmp","/bin/sh","-ec", """
dpkg --no-triggers -i /fixture.deb
dpkg-query -W -f='status=${Status} version=${Version}\n' intentos
intentosd --version
intentosctl --version
intentos-quick-chat-migrate --help >/dev/null
printf '["benign fixture"]' | intentos-import-redact
mkdir -p /home/test/.config/intentos
printf 'keep' > /home/test/.config/intentos/sentinel
intentos-launcher --smoke-rpc >/tmp/rpc.json
/usr/bin/python3 -c 'import json; d=json.load(open("/tmp/rpc.json")); assert d["ok"]; print("RPC",d["result"]["registered_capabilities"],d["result"]["runtime_mode"])'
dpkg --no-triggers -i /fixture.deb >/dev/null
dpkg --no-triggers -r intentos >/dev/null
test ! -e /usr/bin/intentosd && test "$(cat /home/test/.config/intentos/sentinel)" = keep
echo 'PASS dpkg install -> same-version reinstall -> remove; synthetic preference survives'
"""]
try:
    subprocess.run(cmd,check=True)
finally:
    temporary.cleanup()
