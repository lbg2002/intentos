#!/usr/bin/python3
"""Synthetic warm index, real GTK edit -> correctly mapped candidate after-paint (no key/IME nor action)."""
import argparse, json, math, os, runpy, sys, time
from pathlib import Path
if os.environ.get("QC_ISOLATED_DESKTOP")!="1" or not os.environ.get("WAYLAND_DISPLAY"):
    raise SystemExit("Use isolated Wayland, private bus, offline synthetic HOME.")
p=argparse.ArgumentParser(description=__doc__);p.add_argument("launcher",type=Path);p.add_argument("output",type=Path)
p.add_argument("--rows",type=int,default=1000);p.add_argument("--samples",type=int,default=100);a=p.parse_args()
if not 20<=a.rows<=16384 or not 1<=a.samples<=1000:p.error("fixture/sample bounds")
import gi
gi.require_version("Gtk","4.0")
from gi.repository import GLib,Gtk
launcher=a.launcher.resolve();sys.path.insert(0,str(launcher.parent))
from quick_chat_search import Catalog
report={"metric":"warm synthetic in-memory index, Gtk.TextBuffer edit to correct visible row after-paint; no IO, keyboard, IME, or backend action",
        "index_rows":a.rows,"requested":a.samples,"durations_ms":[],"failure":None,"complete":False}
state={"start":0,"expected":None,"examined":None}
def finish(err=None):
    report["failure"]=err
    v=sorted(report["durations_ms"])
    if v:
        for k,f in (("p50_ms",.5),("p95_ms",.95),("max_ms",1)):
            report[k]=v[math.ceil(len(v)*f)-1]
    report["complete"]=len(v)==a.samples and not err
    tmp=a.output.with_suffix(".partial");tmp.write_text(json.dumps(report,indent=2)+"\n");os.replace(tmp,a.output)
    app=Gtk.Application.get_default()
    if app:app.quit()
    return False
def prepare():
    app=Gtk.Application.get_default()
    s=getattr(app,"quick_surface",None)
    if not s or not s.compact or not app.win.get_mapped() or s.loading:return True
    rows=[{"name":"Fixture%05d"%i,"desktop_id":"org.fixture.Q%05d.desktop"%i,"source":"synthetic"} for i in range(a.rows)]
    s.catalog=Catalog({"epoch":"synthetic","valid_ms":120000,"apps":rows})
    s.loaded=time.monotonic()
    def edit():
        i=len(report["durations_ms"])%a.rows
        # The previous query and row are always different.
        state.update(start=time.monotonic_ns(),expected=rows[i]["desktop_id"])
        app.input_buf.set_text(rows[i]["name"])
        return False
    def painted(_):
        if not state["expected"] or not s.listed or s.listed[0][0].desktop_id!=state["expected"]: return
        if not s.listed[0][1].get_mapped():return
        report["durations_ms"].append((time.monotonic_ns()-state["start"])/1e6);state["expected"]=None
        if len(report["durations_ms"])==a.samples:GLib.idle_add(finish)
        else:GLib.timeout_add(20,edit)
    app.win.get_frame_clock().connect("after-paint",painted)
    GLib.idle_add(edit);return False
GLib.timeout_add(100,prepare);GLib.timeout_add_seconds(45,lambda:finish("timeout"))
sys.argv=[str(launcher),"--show","--layout=launcher"]
try:runpy.run_path(str(launcher),run_name="__main__")
except SystemExit:pass
if not report["complete"]:raise SystemExit(1)
