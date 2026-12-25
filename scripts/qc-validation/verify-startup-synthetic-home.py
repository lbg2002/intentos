import json, os, signal, socket, subprocess, sys,time
from pathlib import Path
if os.environ.get("HOME")!="/qa-home" or os.environ.get("XDG_RUNTIME_DIR")!="/qa-home/run" or not Path("/qa-fixture/mock.so").is_file():
    raise SystemExit("private fixture only")
if os.environ.get("QC_SKIP_SLOW")!="1":Path("/qa-home/slow-drive").mkdir()
app=Path("/qa-home/.local/share/applications")
app.mkdir(parents=True)
(app/"org.intentos.FixtureQa.desktop").write_text("[Desktop Entry]\nType=Application\nName=QC Fixture App\nExec=/usr/bin/true\n")
Path("/qa-home/run").mkdir(mode=0o700)
clock=time.monotonic()
env=dict(os.environ, LD_PRELOAD="/qa-fixture/mock.so")
p=subprocess.Popen(["/qa-bin/intentosd","--repo-root","/qa-source","--no-web"],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
sock=Path("/qa-home/run/intentos/ui.sock")
def call(method):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(.15)
        s.connect(str(sock))
        req={"id":"qa","method":method}
        if method=="quick_chat_catalog":req["params"]={}
        s.sendall((json.dumps(req)+"\n").encode())
        return json.loads(s.makefile("rb").readline())
out={"ready_ms":None,"mock_hit":False,"catalog_fixture_visible":False}
try:
    limit=clock+4
    while time.monotonic()<limit and p.poll() is None:
        try:
            if call("get_status").get("ok") is True:
                out["ready_ms"]=(time.monotonic()-clock)*1000;break
        except (OSError,ValueError):pass
        time.sleep(.02)
    if out["ready_ms"] is not None:
        deadline=time.monotonic()+2
        while time.monotonic()<deadline:
            try:
                r=call("quick_chat_catalog")
                if r.get("ok") and any(x.get("desktop_id")=="org.intentos.FixtureQa.desktop" for x in r.get("result",{}).get("apps",[])):
                    out["catalog_fixture_visible"]=True;break
            except (OSError,ValueError):pass
            time.sleep(.05)
    out["mock_hit"]=Path("/qa-fixture/blocked-marker").is_file()
finally:
    p.terminate()
    try:p.wait(timeout=2)
    except subprocess.TimeoutExpired:p.kill();p.wait()
print(json.dumps(out))
