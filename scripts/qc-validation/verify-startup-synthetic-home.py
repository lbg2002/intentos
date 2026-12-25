import ctypes, json, os, signal, socket, subprocess, sys,time,tomllib
from pathlib import Path
if os.environ.get("HOME")!="/qa-home" or os.environ.get("XDG_RUNTIME_DIR")!="/qa-home/run" or not Path("/qa-fixture/mock.so").is_file():
    raise SystemExit("private fixture only")
watch_fd=None
if os.environ.get("QC_SKIP_SLOW")!="1":
    Path("/qa-home/slow-drive").mkdir()
    # IN_ACCESS + IN_OPEN sees real directory traversal, even for direct kernel
    # calls (as opposed to the legacy libc opendir mock). No root permission.
    libc=ctypes.CDLL(None,use_errno=True)
    watch_fd=libc.inotify_init1(os.O_NONBLOCK|os.O_CLOEXEC)
    assert watch_fd>=0 and libc.inotify_add_watch(watch_fd,b"/qa-home/slow-drive",0x00000001|0x00000020)>=0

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
            status=call("get_status")
            if status.get("ok") is True:
                out["file_index_state"]=status.get("result",{}).get("file_index_state")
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
    cfg=Path("/qa-home/.config/intentos/config.toml")
    if cfg.is_file():
        # Only this isolated HOME's synthetic config, never the real user profile.
        config=tomllib.loads(cfg.read_text())
        out["explicit_authorized_root_count"]=len(config["authorized_directories"])

    if watch_fd is not None:
        try:
            out["slow_dir_kernel_event"]=bool(os.read(watch_fd,4096))
        except BlockingIOError:out["slow_dir_kernel_event"]=False
        finally:os.close(watch_fd)
    else:out["slow_dir_kernel_event"]=False
finally:
    p.terminate()
    try:p.wait(timeout=2)
    except subprocess.TimeoutExpired:p.kill();p.wait()
print(json.dumps(out))
