#!/usr/bin/python3
"""Exercise actual GTK visibility through its display-only action in an isolated Wayland session.
No prompt, model, clipboard or action execution. This is not a physical hotkey/seat test.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time

def observer(launcher, trace):
    import gi
    gi.require_version("Gtk","4.0")
    from gi.repository import Gtk
    original=Gtk.Window.present
    def present(win):
        if not getattr(win,"_qa_watch",False):
            win._qa_watch=True
            def note(_w,state):
                with trace.open("a") as f: f.write(state+"\n")
            win.connect("map",note,"shown")
            win.connect("unmap",note,"hidden")
        return original(win)
    Gtk.Window.present=present
    sys.path.insert(0,str(launcher.parent))
    sys.argv=[str(launcher),"--show","--layout=launcher"]
    runpy.run_path(str(launcher),run_name="__main__")

def main():
    if os.environ.get("QC_ISOLATED_DESKTOP")!="1" or not os.environ.get("WAYLAND_DISPLAY"):
        raise SystemExit("Only run in a disposable, private-bus Wayland desktop with synthetic HOME.")
    if len(sys.argv)>1 and sys.argv[1]=="--observe":
        return observer(Path(sys.argv[2]),Path(sys.argv[3]))
    from gi.repository import Gio, GLib
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("launcher",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--cycles",type=int,default=1000)
    a=p.parse_args()
    if not 1<=a.cycles<=1000: p.error("cycles must be between 1 and 1000")
    mod=importlib.util.spec_from_file_location("qc_profile",Path(__file__).with_name("profile-pid.py"))
    profile=importlib.util.module_from_spec(mod);mod.loader.exec_module(profile)
    bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
    def display(action):
        bus.call_sync("org.intentos.Launcher","/org/intentos/Launcher","org.freedesktop.Application","ActivateAction",
                      GLib.Variant("(sava{sv})",("qc-display",[GLib.Variant("s",action+":")],{})),None,
                      Gio.DBusCallFlags.NO_AUTO_START,1500,None)
    report={"metric":"Gio display-only action to real GTK map/unmap, not keyboard/IME or a frame-time benchmark",
            "requested_cycles":a.cycles,"finished_cycles":0,"checkpoints":[],"failures":[],"complete":False}
    def save():
        tmp=a.output.with_suffix(".partial");tmp.write_text(json.dumps(report,indent=2)+"\n");os.replace(tmp,a.output)
    with tempfile.TemporaryDirectory() as td:
        trace=Path(td)/"events";trace.touch()
        proc=subprocess.Popen([sys.executable,__file__,"--observe",str(a.launcher.resolve()),str(trace)],
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        with trace.open() as events:
            def wait(state):
                until=time.monotonic()+4
                while time.monotonic()<until and proc.poll() is None:
                    ln=events.readline()
                    if ln:
                        if ln.strip()!=state: raise RuntimeError("unexpected "+ln.strip())
                        return
                    time.sleep(.004)
                raise TimeoutError("timed out before "+state)
            def check(stage):
                row=profile.read_proc(Path("/proc")/str(proc.pid));row.pop("identity")
                report["checkpoints"].append(dict(cycle=report["finished_cycles"],stage=stage,**row));save()
            try:
                wait("shown");time.sleep(.5);check("visible")
                for i in range(1,a.cycles+1):
                    start=time.monotonic(); display("toggle");wait("hidden");display("show");wait("shown")
                    report["finished_cycles"]=i
                    if i in (1,10,100,250,500,750,a.cycles): check("visible")
                    # Actual toggle debounce is 180 ms. Keep requests separate without removing it.
                    time.sleep(max(0,.205-(time.monotonic()-start)))
                display("toggle");wait("hidden");time.sleep(5);check("settled_hidden")
                report["complete"]=True
            except (RuntimeError,TimeoutError,GLib.Error,ProcessLookupError) as exc:
                report["failures"].append({"cycle":report["finished_cycles"],"type":type(exc).__name__})
            finally:
                if proc.poll() is None:proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
                save()
    return 0 if report["complete"] else 1
if __name__=="__main__": raise SystemExit(main())
