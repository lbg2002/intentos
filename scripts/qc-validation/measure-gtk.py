"""Isolated GTK measurement: time from entry-process spawn to actual after-paint of an editable window.
No text is typed, read or stored. Not a physical keyboard-to-screen photon measurement.
"""
import argparse,json,math,os,subprocess,sys,tempfile,time
from pathlib import Path

def observe(launcher,args,report):
    import gi,runpy
    gi.require_version("Gtk","4.0")
    from gi.repository import Gtk
    present=Gtk.Window.present
    def observed(win):
        result=present(win)
        clock=win.get_frame_clock()
        if clock:
            holder=[None]
            def painted(c):
                focus=win.get_focus()
                if not win.get_mapped():return
                entry=isinstance(focus,Gtk.TextView) and focus.get_editable() and focus.get_mapped()
                with report.open("a") as f: f.write(json.dumps({"t":time.monotonic_ns(),"editable_logical_focus":bool(entry),"active":win.is_active()})+"\n")
                c.disconnect(holder[0])
            holder[0]=clock.connect("after-paint",painted)
        return result
    Gtk.Window.present=observed
    sys.path.insert(0,str(launcher.parent))
    sys.argv=[str(launcher),*args]
    runpy.run_path(str(launcher),run_name="__main__")

def main():
    if os.environ.get("QC_ISOLATED_DESKTOP")!="1" or not os.environ.get("WAYLAND_DISPLAY"):
        raise SystemExit("Use a dedicated Wayland compositor, private D-Bus, network + synthetic HOME before measuring.")
    if len(sys.argv)>1 and sys.argv[1]=="__observe__":
        observe(Path(sys.argv[2]),sys.argv[4:],Path(sys.argv[3]))
        return
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("launcher",type=Path);p.add_argument("out",type=Path)
    p.add_argument("--count",type=int,default=20);p.add_argument("--hot",type=int,default=0)
    p.add_argument("--layout",choices=("classic","launcher"))
    a=p.parse_args()
    if not 1<=a.count<=100 or not 0<=a.hot<=1000: p.error("sample count out of range")
    a.launcher=a.launcher.resolve()
    args=(["--show","--layout="+a.layout] if a.layout else [])
    def wait_frame(proto,pid,start,seen):
        stop=start+5_000_000_000
        while time.monotonic_ns()<stop and pid.poll() is None:
            if proto.is_file():
                lines=proto.read_text().splitlines()
                if len(lines)>seen:
                    try: row=json.loads(lines[seen])
                    except (ValueError,IndexError): continue
                    return dict(ms=(row.pop("t")-start)/1e6,**row)
            time.sleep(.004)
        return {"error":"exited" if pid.poll() is not None else "timeout"}
    def summary(rows):
        good=sorted(s["ms"] for s in rows if "ms" in s)
        return {"n":len(rows),"failures":len(rows)-len(good),"editable":sum(x.get("editable_logical_focus",False) for x in rows),
                "p50_ms":good[math.ceil(.50*len(good))-1] if good else None,"p95_ms":good[math.ceil(.95*len(good))-1] if good else None,"max_ms":max(good,default=None),"samples":rows}
    cold=[];hot=[]
    def checkpoint(complete=False):
        report={"metric":"entry process to GTK after-paint observed in primary; not physical shortcut; no backend execution",
                "requested_cold":a.count,"requested_hot":a.hot,"complete":complete,
                "cold":summary(cold),"hot":summary(hot)}
        temp=a.out.with_name(a.out.name+".partial")
        temp.write_text(json.dumps(report,indent=2)+"\n")
        os.replace(temp,a.out)
    checkpoint()
    with tempfile.TemporaryDirectory() as td:
        for i in range(a.count):
            proto=Path(td)/str(i)
            start=time.monotonic_ns()
            proc=subprocess.Popen([sys.executable,__file__,"__observe__",a.launcher,proto,*args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                cold.append(wait_frame(proto,proc,start,0));checkpoint()
                if i==a.count-1 and a.hot and a.layout and "ms" in cold[-1]:
                    for j in range(a.hot):
                        try:
                            cmd=[sys.executable,str(a.launcher)]
                            hidden=subprocess.run(cmd+["--toggle"],timeout=4,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                            if hidden.returncode: raise RuntimeError()
                            # Genuine second instance must forward the explicit display intent.
                            start=time.monotonic_ns()
                            show=subprocess.Popen(cmd+["--show"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                            try: hot.append(wait_frame(proto,proc,start,j+1));checkpoint()
                            finally:
                                try:show.wait(timeout=1)
                                except subprocess.TimeoutExpired:show.kill();show.wait()
                            time.sleep(.2) # distinct physical-equivalent requests, not key-repeat stress
                            if "error" in hot[-1]:break
                        except (OSError,subprocess.TimeoutExpired,RuntimeError):
                            hot.append({"error":"activation failed"});break
            finally:
                if proc.poll() is None:proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
    checkpoint(len(cold)==a.count and len(hot)==a.hot)
if __name__=="__main__":main()
