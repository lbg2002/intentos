#!/usr/bin/env python3
"""Measure real Release process creation -> first successful private read-only get_status.
Not a window, physical hotkey or model benchmark. Supply a dedicated isolated test HOME.
"""
import argparse, json, math, os, signal, socket, subprocess, tempfile, time
from pathlib import Path

def rpc(path):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(.5)
        s.connect(str(path))
        # GetStatus is a unit variant: unlike module_rpc it has no params object.
        s.sendall(b'{"id":"bench","method":"get_status"}\n')
        reply=json.loads(s.makefile("rb").readline())
        return reply.get("ok") is True

def stop(proc):
    if proc.poll() is not None:
        return
    proc.send_signal(signal.SIGINT)
    try: proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("exe",type=Path);ap.add_argument("repo",type=Path)
    ap.add_argument("output",type=Path);ap.add_argument("--count",type=int,default=20)
    ap.add_argument("--idle",action="store_true",help="also sample the quiet core every 10s for 10 minutes")
    args=ap.parse_args()
    if not 1 <= args.count <= 200: ap.error("count 1–200")
    args.output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="intentos-qc-core-") as root:
        stub=Path(root)
        h=stub/"home";h.mkdir(mode=0o700)
        env={"HOME":str(h),"XDG_CONFIG_HOME":str(h/"config"),"XDG_DATA_HOME":str(h/"data"),
             "XDG_CACHE_HOME":str(h/"cache"),"XDG_STATE_HOME":str(h/"state"),"XDG_RUNTIME_DIR":str(h/"run"),
             "PATH":"/usr/bin:/bin","LANG":"C.UTF-8","DBUS_SESSION_BUS_ADDRESS":"unix:path="+str(stub/"missing-bus")}
        (h/"run").mkdir(mode=0o700)
        def spawn(d):
            return subprocess.Popen([args.exe.resolve(),"--base-dir",d,"--no-web","--repo-root",args.repo.resolve()],
                                    cwd=h,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        samples=[]
        for i in range(args.count):
            d=stub/str(i); start=time.monotonic_ns();p=spawn(d);err="timeout"
            try:
                while (time.monotonic_ns()-start)<10_000_000_000 and p.poll() is None:
                    try:
                        if rpc(d/"run/ui.sock"):
                            samples.append({"ms":(time.monotonic_ns()-start)/1e6})
                            break
                        err="invalid status"
                    except (OSError,ValueError):
                        pass
                    time.sleep(.002)
                else: samples.append({"error":err if p.poll() is None else "exited"})
            finally: stop(p)
        good=sorted(x["ms"] for x in samples if "ms" in x)
        report={"metric":"spawn to first positive get_status over ui.sock, new empty XDG data, OS caches not flushed",
                "samples":samples,"failures":len(samples)-len(good),"count":len(samples),
                "p50_ms":good[math.ceil(.5*len(good))-1] if good else None,"p95_ms":good[math.ceil(.95*len(good))-1] if good else None,
                "max_ms":max(good,default=None)}
        (args.output/"core-start.json").write_text(json.dumps(report,indent=2)+"\n")
        if args.idle:
            p=spawn(stub/"idle")
            try:
                for i in range(150):
                    try:
                        if rpc(stub/"idle/run/ui.sock"): break
                    except OSError: pass
                    time.sleep(.1)
                else: raise RuntimeError("idle daemon did not become ready")
                # Separate readiness/warm-up from idle; no status polling during measurement.
                time.sleep(5)
                with (args.output/"core-idle.json").open("w") as f:
                    subprocess.run(["/usr/bin/python3",str(Path(__file__).with_name("profile-pid.py")),str(p.pid)],
                                   stdout=f,check=True)
            finally: stop(p)
        if len(good)!=len(samples): raise SystemExit(1)
if __name__=="__main__": main()
