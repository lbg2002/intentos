"""Render only this application’s widgets; no screen capture or desktop access."""
from pathlib import Path
import os
import runpy
import sys
import time

if os.environ.get("QC_ISOLATED_DESKTOP") != "1" or not os.environ.get("INTENTOS_BASE_DIR") or not os.environ.get("QC_SHOTS"):
    sys.exit("Requires isolated desktop, empty HOME, INTENTOS_BASE_DIR and QC_SHOTS output folder.")
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "desktop/gtk-fallback"))
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib
from quick_chat_search import Catalog
src = runpy.run_path(str(root / "desktop/gtk-fallback/intentos-launcher.py"), run_name="qc_shot")


def draw(app, win):
    ctx = GLib.MainContext.default()
    def settle():
        end = time.monotonic() + .15
        while time.monotonic() < end:
            while ctx.pending():
                ctx.iteration(False)
            time.sleep(.003)

    def shoot(name):
        settle()
        p = Gtk.WidgetPaintable.new(win)
        snap = Gtk.Snapshot.new()
        w, h = win.get_width(), win.get_height()
        p.snapshot(snap, w, h)
        node = snap.to_node()
        if node is None:
            raise ValueError("empty GTK snapshot")
        tex = win.get_renderer().render_texture(node)
        tex.save_to_png(str(Path(os.environ["QC_SHOTS"]) / (name + ".png")))
        print(name, w, h)

    win.present()
    for theme in ("light", "dark"):
        app._apply_theme(theme == "light")
        for mode in ("classic", "immersive", "capsule", "launcher"):
            app.quick_surface.apply(mode)
            win.present()
            shoot(mode + "-" + theme)

    # Fixtures exercise actual widgets. No research/model answer, installed app,
    # desktop catalogue or personal information is requested for these screenshots.
    ui = app.quick_surface
    ui.catalog = Catalog({"epoch": "fixture", "valid_ms": 120000, "apps": [
        {"desktop_id": "example.notebook.desktop", "name": "笔记本", "source": "测试系统目录"},
        {"desktop_id": "example.notes.desktop", "name": "笔记", "source": "测试本地目录"},
    ]})
    ui.loaded = time.monotonic()
    app._set_input_text("笔记")
    settle()
    ui.key(__import__("gi.repository.Gdk", fromlist=["Gdk"]).KEY_Down)
    for theme in ("light","dark"):
        app._apply_theme(theme == "light")
        shoot("choices-" + theme)
    app._set_input_text("")
    app._append_user_bubble("怎么把两张照片并排比较？", False)
    app._append_assistant_turn({"reply_markdown": "在图库中选中两张照片，再打开 **对比**。\n\n放大其中一张查看细节；联动缩放时，两边会保持相同的观察位置。"}, "fixture")
    for theme in ("light","dark"):
        app._apply_theme(theme == "light")
        shoot("answer-" + theme)
    return 0


sys.exit(src["run_gtk_app"](inspect_ui=draw))
