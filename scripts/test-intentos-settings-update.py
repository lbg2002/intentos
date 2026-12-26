"""Isolated actual GTK settings/navigation test, with explicit simulated update backend."""
import os,sys,time,runpy,types
from pathlib import Path
if os.getenv("QC_ISOLATED_DESKTOP")!="1" or not os.getenv("INTENTOS_BASE_DIR"):
    sys.exit("Isolated GTK desktop required; do not use the host session.")
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"desktop/settings"))
from gi import require_version
require_version("Gtk","4.0")
from gi.repository import Gtk,GLib
src=runpy.run_path(str(root/"desktop/settings/intentos-settings.py"),run_name="qc_update_test")
calls=[]
mode=["current"]
fixture=types.ModuleType("intentos_update")
def installed_state():
    calls.append("local");return {"version":"0.3.1","mode":"deb","display":"模拟安装方式 · DEB"}
def check_update(installed=None,cancel=None):
    calls.append("check")
    if mode[0]=="failure": raise RuntimeError("模拟：网络不可用")
    if mode[0] in ("available","user"):
        asset="fixture.tar.gz" if mode[0]=="user" else "fixture.deb"
        return {"status":"available","version":"0.4.0","message":"模拟：有新版本，尚未下载","asset":asset,"notes":"修复问题 <b>纯文本</b>"}
    return {"status":"current","version":"0.3.1","message":"模拟：没有更高正式版","asset":None}
def download_update(checked,cancel=None,progress=None):
    calls.append("download")
    if mode[0]=="cancel":
        assert cancel.wait(timeout=2)
        raise RuntimeError("fixture cancelled")
    progress(100,100)
    return Path(os.getenv("HOME"))/"synthetic-only"/checked["asset"]
fixture.installed_state=installed_state
fixture.check_update=check_update
fixture.download_update=download_update
def install_update(checked,path):
    assert path.name == checked["asset"]
    calls.append("install")
    return checked["version"]
fixture.install_update=install_update
sys.modules["intentos_update"]=fixture
def spin(test=lambda:True, timeout=3):
    ctx=GLib.MainContext.default(); end=time.monotonic()+timeout
    while time.monotonic()<end:
        while ctx.pending(): ctx.iteration(False)
        if test(): return
        time.sleep(.01)
    assert test()
def proof(app,win,stack):
    assert not calls
    win.set_default_size(1040,720); win.present()
    stack.set_visible_child_name("about")
    node=stack.get_child_by_name("about").get_child()
    if isinstance(node,Gtk.Viewport):node=node.get_child()
    ctl=node._update_controls
    # ScrolledWindow may insert a Viewport automatically.
    assert len(app._navigation_rows)==13 and app._navigation_rows["about"].is_selected()
    def settled():return ctl["state"]["job"] is None
    def check():
        ctl["check"].emit("clicked");spin(settled)
    check()
    assert "没有更高的正式版" in ctl["status"].get_text()
    assert "0.3.1" in ctl["version"].get_text() and not ctl["confirm_box"].get_visible()
    def shot(name):
        output=os.getenv("QC_SETTINGS_SHOTS")
        if not output:return
        spin(lambda:win.get_mapped() and win.get_width()>0)
        time.sleep(.2);spin()
        paint=Gtk.WidgetPaintable.new(win);snap=Gtk.Snapshot.new()
        paint.snapshot(snap,win.get_width(),win.get_height());node=snap.to_node()
        assert node is not None
        win.get_renderer().render_texture(node).save_to_png(str(Path(output)/name))
    app._apply_theme(False);shot("settings-update-dark.png")
    app._apply_theme(True);shot("settings-update-light.png")
    mode[0]="failure";check()
    assert "未完成" in ctl["status"].get_text() and "网络不可用" in ctl["detail"].get_text()
    assert not ctl["confirm_box"].get_visible();shot("settings-update-failure.png")
    mode[0]="available";check()
    assert ctl["confirm_box"].get_visible() and "0.4.0" in ctl["status"].get_text()
    assert ctl["body"].get_text()=="修复问题 <b>纯文本</b>"
    ctl["dismiss"].emit("clicked")
    assert not ctl["confirm_box"].get_visible() and "download" not in calls
    check()
    mode[0]="cancel";ctl["confirm"].emit("clicked")
    ctl["cancel"].emit("clicked");spin(settled)
    assert "已取消" in ctl["status"].get_text() and "install" not in calls
    for index,channel in enumerate(("available","user"),1):
        mode[0]=channel;check()
        ctl["confirm"].emit("clicked");ctl["confirm"].emit("clicked");spin(settled)
        assert "已更新至 0.4.0" in ctl["status"].get_text()
        assert calls.count("install")==index
    # Native navigation: select an old page then a new page, verify both directions.
    row=app._navigation_rows["permissions"];row.get_parent().select_row(row)
    assert stack.get_visible_child_name()=="permissions"
    row=app._navigation_rows["interaction"];row.get_parent().select_row(row)
    assert stack.get_visible_child_name()=="interaction"
    assert row.grab_focus()
    assert calls.count("download")==3
    print("13 grouped native pages; explicit-check/current/error/consent/cancel/verified UI fixture: passed")
sys.exit(src["run_settings_ui"](smoke_ui=True, inspect_ui=proof))
