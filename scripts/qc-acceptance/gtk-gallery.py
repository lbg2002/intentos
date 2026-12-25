"""Render only this application’s widgets; no screen capture or desktop access."""
import runpy,sys,os,time
from pathlib import Path
if os.environ.get("QC_ISOLATED_DESKTOP")!="1" or not os.environ.get("INTENTOS_BASE_DIR") or not os.environ.get("QC_SHOTS"):
    sys.exit("Requires isolated desktop, empty HOME, INTENTOS_BASE_DIR and QC_SHOTS output folder.")
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/"desktop/gtk-fallback"))
from gi import require_version
require_version("Gtk","4.0")
from gi.repository import Gtk,GLib,Gdk
src=runpy.run_path(str(root/"desktop/gtk-fallback/intentos-launcher.py"),run_name="qc_shot")
def shot(app,win):
    win.present()
    for theme in ("light","dark"):
        app._apply_theme(theme=="light")
        for mode in ("classic","immersive","capsule","launcher"):
            app.quick_surface.apply(mode)
            win.present()
            end=time.monotonic()+.15
            ctx=GLib.MainContext.default()
            while time.monotonic()<end:
                while ctx.pending():ctx.iteration(False)
                time.sleep(.003)
            paint=Gtk.WidgetPaintable.new(win)
            snap=Gtk.Snapshot.new()
            w,h=win.get_width(),win.get_height()
            paint.snapshot(snap,w,h)
            node=snap.to_node()
            if node is None:raise ValueError("empty GTK snapshot")
            tex=win.get_renderer().render_texture(node)
            dest=Path(os.environ["QC_SHOTS"])/(mode+"-"+theme+".png")
            tex.save_to_png(str(dest));print(mode,theme,w,h)
    return 0
sys.exit(src["run_gtk_app"](inspect_ui=shot))
