"""Native GTK input/send/receipt regression. Synthetic, offline core; no app launched."""
import os,sys,runpy,time,threading
from pathlib import Path
if os.environ.get("QC_ISOLATED_DESKTOP")!="1" or not os.environ.get("INTENTOS_BASE_DIR"):
    sys.exit("requires isolated desktop")
src=Path(__file__).resolve().parents[1]/"desktop/gtk-fallback";sys.path.insert(0,str(src))
from gi import require_version
require_version("Gtk","4.0")
from gi.repository import Gtk,GLib,Gdk
from quick_chat_search import Catalog
from quick_chat_surface import display_context
from types import SimpleNamespace
from quick_chat_notifications import TurnNotifications
mod=runpy.run_path(str(src/"intentos-launcher.py"),run_name="qc_visible_turn")
globals_=mod["run_gtk_app"].__globals__
calls=[]; notices=[]; cancelling=threading.Event(); fixture_mode=["answer"]
def fake_turn(**kw):
    calls.append(("turn",kw["text"],kw["session_id"]))
    if fixture_mode[0]=="cancel":
        assert cancelling.wait(3)
        return {"ok":False,"task_status":"cancelled","reply_markdown":"合成：已取消"}
    if fixture_mode[0]=="error":
        return {"ok":False,"task_status":"failed","reply_markdown":"合成：请求失败 token 不应通知"}
    if fixture_mode[0]=="approval":
        return {"ok":True,"task_status":"waiting_approval","reply_markdown":"合成：等待审批",
            "pending_approval":{"approval_id":"fixture","nonce":"nonce","digest":"digest","capability_id":"test","summary":"合成操作"}}
    time.sleep(.08)
    return {"ok":True,"task_status":"completed","reply_markdown":"合成答案：收到 "+kw["text"],"session_id":kw["session_id"]}
globals_["execute_chat_turn_sync"]=fake_turn
globals_["poll_turn_events_sync"]=lambda *_:{"found":False,"events":[]}
globals_["cancel_scoped_turn"]=lambda tid:cancelling.set() or calls.append(("cancel",tid)) or "核心已停止"
def wait(test=lambda:True,timeout=3):
    ctx=GLib.MainContext.default();end=time.monotonic()+timeout
    while time.monotonic()<end:
        while ctx.pending():ctx.iteration(False)
        if test():return
        time.sleep(.01)
    raise AssertionError("timed out")
def capture(win,name):
    if not os.environ.get("QC_SHOTS"):return
    wait(lambda:win.get_mapped() and win.get_width()>0)
    time.sleep(.12);wait()
    paint=Gtk.WidgetPaintable.new(win);snap=Gtk.Snapshot.new()
    paint.snapshot(snap,win.get_width(),win.get_height())
    node=snap.to_node()
    if node:win.get_renderer().render_texture(node).save_to_png(str(Path(os.environ["QC_SHOTS"])/name))
def exercise(app,win):
    surface=app.quick_surface
    display=Gdk.Display.get_default()
    current_context=display_context(display)
    assert current_context, display.get_name()
    def fake_display(typ,name):
        return SimpleNamespace(__gtype__=SimpleNamespace(name=typ),get_name=lambda:name)
    for bad in ("localhost:0","192.0.2.1:1",":1/abc",":1\n"):
        assert display_context(fake_display("GdkX11Display",bad)) is None
    for bad in ("/tmp/wayland-0","../wayland-0","..","wayland/1"):
        assert display_context(fake_display("GdkWaylandDisplay",bad)) is None
    assert display_context(fake_display("GdkWaylandDisplay","wayland-1"))=={"wayland":"wayland-1","x11":None}
    app.quick_notifications=TurnNotifications(app,lambda *args:notices.append(args))
    app._refresh_memory_hints_async=lambda:None
    app.security_posture={"security_mode":"balanced","read_only":False}
    win.present()
    def rpc(method, data, **_):
        calls.append((method,data))
        if method=="quick_chat_launch":return {"ok":True,"result":{"status":"requested_unverified","terminal":False}}
        if method=="quick_chat_launch_status":return {"ok":True,"result":{"status":"unverifiable","terminal":True}}
        return {"ok":False}
    surface.rpc=rpc
    surface.catalog=Catalog({"epoch":"fixture","valid_ms":120000,"apps":[{"desktop_id":"fixture-browser.desktop","name":"浏览器","aliases":["browser"],"source":"合成目录"}]})
    surface.loaded=time.monotonic()
    surface.apply("launcher")
    sid=app.session_id
    def text(q): app._set_input_text(q);wait()
    def key(k): return app.on_input_key_pressed(None,k,0,Gdk.ModifierType(0))
    def enter(q): text(q);assert key(Gdk.KEY_Return);wait(lambda:not app.turn_busy);assert app.chat_scroll.get_visible()
    for q in ("你好","hello","打开不存在应用"):
        enter(q)
        assert calls[-1][:3]==("turn",q,sid)
    surface.collapse_to_pill();assert not app.chat_scroll.get_visible()
    text("继续聊一下");app.send_btn.emit("clicked")
    assert app.turn_busy and app.chat_scroll.get_visible()
    wait(lambda:not app.turn_busy);assert not surface.restore_btn.get_visible()
    capture(win,"visible-reply.png")
    n=len(calls)
    app.composing=True;text("中文组合");key(Gdk.KEY_Return);app.send_btn.emit("clicked")
    assert len(calls)==n
    app.composing=False
    text("2+3");assert key(Gdk.KEY_Return)
    assert len(calls)==n and "5" in surface.notice.get_label()
    text("打开浏览器");key(Gdk.KEY_Return)
    assert surface.selection>=0 and not any(x[0]=="quick_chat_launch" for x in calls)
    key(Gdk.KEY_Return)
    wait(lambda:surface.verification is not None)
    surface.notice.emit("clicked")
    wait(lambda:surface.flight is None and surface.verification is None)
    assert sum(x[0]=="quick_chat_launch" for x in calls)==1
    assert sum(x[0]=="quick_chat_launch_status" for x in calls)==1
    sent=next(d for m,d,*_ in calls if m=="quick_chat_launch")
    read=next(d for m,d,*_ in calls if m=="quick_chat_launch_status")
    assert sent["display_context"]==current_context and set(read)=={"epoch","request_id"}
    assert "XAUTHORITY" not in str(sent) and "DBUS_SESSION_BUS_ADDRESS" not in str(sent)
    assert not surface.notice.get_visible()  # successful system-notification substitute, no duplicate blue bar
    assert len(notices)==1 and "fixture" not in str(notices)
    old_delivery=app.quick_notifications._deliver
    app.quick_notifications._deliver=lambda *_:(_ for _ in ()).throw(RuntimeError("no desktop"))
    surface.launch_hint("未能确认 · 合成 fallback","launch_unverified","fixture-fallback")
    assert surface.notice.get_visible() and "未能确认" in surface.notice.get_label()
    wait(lambda:not surface.notice.get_visible(),timeout=4)
    app.quick_notifications._deliver=old_delivery
    for mode in ("classic","immersive","capsule","launcher"):
        surface.apply(mode);enter("问候 "+mode)
    fixture_mode[0]="error";enter("失败示例")
    assert "随问任务未完成" in str(notices) and "token" not in str(notices)
    fixture_mode[0]="approval";surface.collapse_to_pill();enter("需要确认")
    assert app._last_approval_ui_bundle["b_once"].get_visible()
    assert app.chat_scroll.get_visible()
    fixture_mode[0]="cancel";text("停止示例");app.send_btn.emit("clicked")
    assert app.turn_busy;app.send_btn.emit("clicked")
    wait(lambda:not app.turn_busy)
    assert sum(x[0]=="cancel" for x in calls)==1
    assert not app.css_errors,app.css_errors
    print("native GTK: CJK/hello/unknown-app/explicit-send/continued/IME fixture/calc/app candidate/terminal/cancel/approval/all 4 layouts passed")
    return 0
sys.exit(mod["run_gtk_app"](inspect_ui=exercise))
