"""Synthetic stacked local mounts and scoped explicit reindex, no actual user data."""
import json,os,socket,sqlite3,subprocess,time
from pathlib import Path
assert os.environ.get("HOME")=="/qa-home" and os.environ.get("XDG_RUNTIME_DIR")=="/qa-home/run"
cfg=Path("/qa-home/.config/intentos");cfg.mkdir(parents=True)
(cfg/"config.toml").write_text('authorized_directories=["/tmp/qc-allow"]\n')
Path("/qa-home/run").mkdir(mode=0o700)
root=Path("/tmp/qc-allow")
assert (root/"cross").is_dir()
(root/"local.txt").write_text("fixture")
(root/"cross/remote.txt").write_text("fixture")
out=Path("/tmp/qc-deny");out.mkdir();(out/"outside.txt").write_text("fixture")
(root/"link.txt").symlink_to(out/"outside.txt")
matches=[line for line in Path("/proc/self/mountinfo").read_text().splitlines() if line.split()[4]=="/tmp"]
assert len(matches)>=2, "requires two /tmp mounts"
p=subprocess.Popen(["/qa-bin/intentosd","--repo-root","/qa-source","--no-web"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
sock=Path("/qa-home/run/intentos/ui.sock")
def rpc(m,timeout=.5):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(timeout);s.connect(str(sock));s.sendall((json.dumps({"id":"qa","method":m})+"\n").encode());return json.loads(s.makefile('rb').readline())
try:
    wait=time.monotonic()+3
    while time.monotonic()<wait and p.poll() is None:
        try:
            r=rpc("get_status")
            if r.get("ok"):break
        except (OSError,ValueError):pass
        time.sleep(.02)
    else:raise RuntimeError("IPC not ready")
    r=rpc("reindex_resources",6)
    assert r.get("ok"),r.get("error")
    db="/qa-home/.cache/intentos/index.db"
    with sqlite3.connect("file:"+db+"?mode=ro",uri=True) as conn:
        paths=[x[0] for x in conn.execute("SELECT path FROM files")]
    expected=[str(root/"local.txt")]
    print(json.dumps({"same_path_mounts":len(matches),"indexed_expected_local":paths==expected,"indexed_files":len(paths),"claimed_file_index_state":r["result"].get("file_index_state")}))
finally:
    p.terminate()
    try:p.wait(timeout=2)
    except subprocess.TimeoutExpired:p.kill();p.wait()
