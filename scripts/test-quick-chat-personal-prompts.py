"""Isolated real GTK quick template draft-only selection and privacy contract."""
import sys,os,runpy,time
from pathlib import Path
if os.getenv("QC_ISOLATED_DESKTOP")!="1" or not os.getenv("INTENTOS_BASE_DIR"):sys.exit("isolated desktop required")
p=Path(__file__).resolve().parents[1]/"desktop/gtk-fallback";sys.path.insert(0,str(p))
from gi import require_version
require_version("Gtk","4.0")
from gi.repository import Gtk,GLib,Gdk
from quick_chat_prompts import validate,defaults,matches
m=runpy.run_path(str(p/"intentos-launcher.py"),run_name="fixture")
g=m["run_gtk_app"].__globals__;calls=[];sent=[]
def rpc(domain,action,params,**_):
    calls.append((domain,action,params))
    return {"ok":True,"result":{"data":{"quick_prompts":[{"id":"fixture","label":"合成模板","slash":"/fixture","prompt":"合成草稿内容：\n"}]}}}
g["call_module_rpc"]=rpc
def wait(test=lambda:True,seconds=3):
    end=time.monotonic()+seconds;ctx=GLib.MainContext.default()
    while time.monotonic()<end:
        while ctx.pending():ctx.iteration(False)
        if test():return
        time.sleep(.012)
    raise AssertionError("timed out")
def exercise(app,win):
    assert not calls
    surface=app.quick_surface
    surface.ensure_catalog=lambda:None
    app._send_prompt=lambda text:sent.append(text)
    win.present();surface.apply("launcher")
    app._set_input_text("/fixture")
    wait(lambda:not surface.prompt_loading and bool(surface.prompt_rows))
    app.on_input_key_pressed(None,Gdk.KEY_Return,0,Gdk.ModifierType(0))
    assert app._get_input_text()=="合成草稿内容：\n" and not sent
    # Explicit send only after the user sees the editable expanded prompt.
    app.send_btn.emit("clicked");assert sent==["合成草稿内容："]
    app._set_input_text("/fixture");app.composing=True
    app.on_input_key_pressed(None,Gdk.KEY_Return,0,Gdk.ModifierType(0))
    assert app._get_input_text()=="/fixture" and len(sent)==1
    app.composing=False;app._set_input_text("")
    app.incognito=True;app._qc_template_cache=None
    n=len(calls)
    app._set_input_text("/explain");wait(lambda:not surface.prompt_loading and bool(surface.prompt_rows))
    app.on_input_key_pressed(None,Gdk.KEY_Return,0,Gdk.ModifierType(0))
    assert "Linux" in app._get_input_text() and len(calls)==n and len(sent)==1
    app.incognito=False;app._qc_template_cache=None
    for mode in ("classic","capsule","immersive"):
        surface.apply(mode);app._set_input_text("");app._set_input_text("/fixture")
        # First Enter may have to wait for the local config RPC.
        app.on_input_key_pressed(None,Gdk.KEY_Return,0,Gdk.ModifierType(0))
        wait(lambda:not surface.prompt_loading)
        if app._get_input_text()=="/fixture":app.on_input_key_pressed(None,Gdk.KEY_Return,0,Gdk.ModifierType(0))
        assert app._get_input_text()=="合成草稿内容：\n" and len(sent)==1
    # Template schema: [] is explicit none, null is defaults, aliases remain.
    assert validate([])==[] and len(validate(None))==12 and matches(defaults(),"/解释")
    try:validate([dict(defaults()[0]),dict(defaults()[0])])
    except ValueError:pass
    else:raise AssertionError("duplicate accepted")
    assert not app.css_errors
    print("native GTK: custom slash draft only, explicit send, composition guard, private built-ins with zero RPC, all four layouts passed")
    return 0
sys.exit(m["run_gtk_app"](inspect_ui=exercise))
