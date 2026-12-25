#!/usr/bin/python3
"""Collect separate core/GTK /proc samples for one real, verified synthetic desktop state.
Always use a NEW output directory. No model or user data. See qa-performance.md.
"""
import argparse,json,os,runpy,signal,subprocess,sys,tempfile,time
from pathlib import Path

def observe(launcher,log,args):
    import gi
    gi.require_version("Gtk","4.0")
    from gi.repository import Gtk
    original=Gtk.Window.present
    def present(win):
        if not getattr(win,"_qc_idle_observing",False):
            win._qc_idle_observing=True
            def mark(w,*_):
                with log.open("a") as f:f.write(("shown" if w.get_mapped() else "hidden")+"\n")
            win.connect("map",mark);win.connect("unmap",mark)
        return original(win)
    Gtk.Window.present=present
    sys.path.insert(0,str(launcher.parent));sys.argv=[str(launcher),*args]
    runpy.run_path(str(launcher),run_name="__main__")

def main():
    if os.environ.get("QC_ISOLATED_DESKTOP")!="1" or not os.environ.get("WAYLAND_DISPLAY"):
        raise SystemExit("Only run in your own offline isolated Wayland test compositor with a private session bus.")
    if len(sys.argv)>1 and sys.argv[1]=="--observe":return observe(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4:])
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("daemon",type=Path);p.add_argument("repo",type=Path)
    p.add_argument("state",choices=("no-window","visible","hidden"))
    p.add_argument("output",type=Path);p.add_argument("--legacy",action="store_true")
    p.add_argument("--count",type=int,default=61);p.add_argument("--interval",type=float,default=10)
    a=p.parse_args()
    if a.legacy and a.state=="hidden":p.error("old entry has no comparable hide state")
    if not 2<=a.count<=10001 or not .05<=a.interval<=600:p.error("out of sampling range")
    a.output.mkdir(parents=True,exist_ok=False)
    quiet={"stdout":subprocess.DEVNULL,"stderr":subprocess.DEVNULL};procs={};monitors=[]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);state=root/"daemon";env=dict(os.environ,HOME=td,INTENTOS_BASE_DIR=str(state))
        def wait(check,what):
            for _ in range(120):
                if check():return
                time.sleep(.05)
            raise RuntimeError("did not observe "+what)
        try:
            procs["core"]=subprocess.Popen([a.daemon.resolve(),"--no-web","--repo-root",a.repo.resolve(),"--base-dir",state],env=env,**quiet)
            wait(lambda:(state/"run/ui.sock").is_socket(),"core socket")
            launcher=a.repo.resolve()/"desktop/gtk-fallback/intentos-launcher.py"
            if a.state!="no-window":
                trace=root/"visibility"
                args=[] if a.legacy else ["--show","--layout=launcher"]
                procs["gtk"]=subprocess.Popen([sys.executable,__file__,"--observe",launcher,trace,*args],env=env,**quiet)
                def last(s):
                    return trace.is_file() and trace.read_text().splitlines()[-1:]==[s]
                wait(lambda:last("shown"),"real GTK map")
                if a.state=="hidden":
                    subprocess.run([sys.executable,launcher,"--toggle"],env=env,check=True,timeout=5,**quiet)
                    wait(lambda:last("hidden"),"real GTK unmap")
            time.sleep(2)
            for key,child in procs.items():
                with (a.output/(key+".partial")).open("x") as f:
                    monitors.append((key,subprocess.Popen([sys.executable,Path(__file__).with_name("profile-pid.py"),str(child.pid),
                        "--count",str(a.count),"--interval",str(a.interval)],stdout=f,env=env)))
            for key,child in monitors:
                if child.wait()!=0:raise RuntimeError("sampling interrupted")
                f=a.output/(key+".partial");r=json.loads(f.read_text())
                if not r["complete"] or len(r["samples"])!=a.count:raise RuntimeError("incomplete samples")
                f.rename(a.output/(key+".json"))
            (a.output/"complete.txt").write_text(f"state={a.state} count={a.count} interval_s={a.interval} legacy={a.legacy}\n")
        finally:
            for child in [*[m for _,m in monitors],*procs.values()]:
                if child.poll() is None:child.terminate()
                try:child.wait(timeout=3)
                except subprocess.TimeoutExpired:child.kill();child.wait()
if __name__=="__main__":raise SystemExit(main())
