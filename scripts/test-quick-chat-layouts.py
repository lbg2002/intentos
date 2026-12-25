"""GTK widget-level matrix on *isolated* display; no approval, model, or real launch."""
from pathlib import Path
import itertools
import os
import time
import sys
import runpy
import json
if os.environ.get("QC_ISOLATED_DESKTOP")!="1" or not os.environ.get("INTENTOS_BASE_DIR"):
    sys.exit("Set up an isolated desktop/session/home first. See QC-06-ui.")
src=Path(__file__).resolve().parents[1]/"desktop/gtk-fallback"
sys.path.insert(0,str(src))
from gi import require_version
require_version("Gtk","4.0")
from gi.repository import Gtk, GLib
import quick_chat_search
from quick_chat_activation import LAYOUTS
launcher=runpy.run_path(str(src/"intentos-launcher.py"),run_name="qc_gtk_test")


def drain():
    end=time.monotonic()+0.06
    ctx=GLib.MainContext.default()
    while time.monotonic()<end:
        while ctx.pending(): ctx.iteration(False)
        time.sleep(.003)


def matrix(app,win):
    calls=[]
    # Synthetic fixture intentionally cannot create a new core task.
    surface=app.quick_surface
    surface.loaded=time.monotonic()
    surface.catalog=quick_chat_search.Catalog({"epoch":"fixture","valid_ms":120000,"apps":[]})
    surface.rpc=lambda *args,**kwargs:calls.append(args) or {"ok":False}
    assert not app.css_errors,app.css_errors
    win.present(); drain()
    surface.pref_data={"quick_chat_blur":"off"}; surface.apply_prefs()
    assert surface.card.has_css_class("qc-opaque")
    surface.pref_data={}; surface.apply_prefs()
    assert not surface.card.has_css_class("qc-opaque")
    counts={}
    for state in ("draft","generating","approval","scrolled"):
        app._clear_box(app.chat_stream)
        app._render_welcome_state()
        app.turn_busy=False
        app._set_input_text("保留草稿 · 选择文字")
        app.input_buf.select_range(app.input_buf.get_iter_at_offset(3),app.input_buf.get_iter_at_offset(7))
        app.clipboard_context="synthetic attachment reference"
        app.active_turn_id="test-only"
        if state!="draft": app._append_user_bubble("fixture",False)
        if state=="generating":
            app._append_thinking_placeholder()
            app.turn_busy=True
        if state=="approval":
            app._append_assistant_turn({"reply_markdown":"synthetic operation","pending_approval":{"approval_id":"fixture","capability_id":"test","nonce":"unit","digest":"unit","arguments":{},"summary":"synthetic"}},"test")
            pending=app._last_approval_ui_bundle
            assert pending
        if state=="scrolled":
            for i in range(35):app._append_user_bubble("synthetic "+str(i),False)
        for a,b in itertools.permutations(LAYOUTS,2):
            surface.apply(a)
            drain()
            if state=="scrolled":
                adj=app.chat_scroll.get_vadjustment()
                adj.set_value((adj.get_upper()-adj.get_page_size())*.3)
                drain()
            before=(app.session_id,app.active_turn_id,app.input_buf,app._get_input_text(),
                tuple(it.get_offset() for it in app.input_buf.get_selection_bounds()),app.clipboard_context,
                app.turn_busy,app.chat_stream.get_first_child())
            assert surface.apply(b) and app.layout==b
            drain()
            after=(app.session_id,app.active_turn_id,app.input_buf,app._get_input_text(),
                tuple(it.get_offset() for it in app.input_buf.get_selection_bounds()),app.clipboard_context,
                app.turn_busy,app.chat_stream.get_first_child())
            assert before==after,(state,a,b,[(i,str(x),str(y)) for i,(x,y) in enumerate(zip(before,after)) if x!=y])
            if surface.compact: assert surface.card.has_css_class("qc-reading")==(state!="draft"), (state,b)
            if state=="approval": assert pending is app._last_approval_ui_bundle
            if state=="scrolled":
                adj=app.chat_scroll.get_vadjustment()
                assert adj.get_value()>0 and adj.get_value()<adj.get_upper()-adj.get_page_size()-3, (state,a,b,adj.get_value(),adj.get_upper(),adj.get_page_size())
        counts[state]=12
    surface.apply("launcher");app.composing=True
    assert not surface.apply("classic") and surface.pending_layout=="classic" and app.layout=="launcher"
    app.composing=False;surface.apply(surface.pending_layout); assert app.layout=="classic"
    assert not calls, calls
    # Even an already rendered candidate is refused once its server lease expires.
    surface.catalog=quick_chat_search.Catalog({"epoch":"old","valid_ms":1,"apps":[{"name":"终端","desktop_id":"t.desktop"}]})
    surface.loaded=time.monotonic()-1
    stale=surface.catalog.rows[0];surface.listed=[(stale,None)]
    surface.launch(surface.generation,stale);drain()
    assert all(args[0]=="quick_chat_catalog" for args in calls),calls
    assert not surface.listed and surface.verification is None
    print(json.dumps({"isolated_gtk_matrix":counts,"css_errors":len(app.css_errors),"execution_calls":sum(x[0]=="quick_chat_launch" for x in calls),"input_method":"simulated preedit guard"}))
    return 0


sys.exit(launcher["run_gtk_app"](inspect_ui=matrix))
