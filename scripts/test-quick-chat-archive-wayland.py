#!/usr/bin/python3
"""Isolated user journey (real GNOME/GTK + intentosd, synthetic history only).
Usage: python3 scripts/test-quick-chat-archive-wayland.py ABSOLUTE_CARGO_TARGET/debug
Writes exclusively below a new temporary home; never uses the caller's session bus/display.
"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parents[1]

def wait_for(fn, seconds=12):
    deadline = time.monotonic() + seconds
    while not fn():
        if time.monotonic() >= deadline: raise RuntimeError("fixture timed out")
        time.sleep(.06)

def walk(widget):
    yield widget
    cur=widget.get_first_child()
    while cur is not None:
        yield from walk(cur)
        cur=cur.get_next_sibling()

def inside(target):
    base=Path(os.environ["INTENTOS_BASE_DIR"])
    assert os.environ.get("WAYLAND_DISPLAY")=="qc-archive-synthetic"
    assert Path.home().parent==Path(tempfile.gettempdir()) and (Path.home()/".qc-archive-fixture").exists()
    os.umask(0o077)
    compositor=subprocess.Popen(["gnome-shell","--headless","--wayland","--no-x11","--virtual-monitor","1000x700","--wayland-display","qc-archive-synthetic"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    daemon=None
    try:
        wait_for(lambda:(Path(os.environ["XDG_RUNTIME_DIR"])/"qc-archive-synthetic").is_socket())
        daemon=subprocess.Popen([target/"intentosd","--base-dir",base,"--no-web","--repo-root",REPO],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        wait_for(lambda:(base/"run/ui.sock").is_socket())
        spec=spec_from_file_location("qc_settings_fixture",REPO/"desktop/settings/intentos-settings.py")
        settings=module_from_spec(spec);spec.loader.exec_module(settings)
        assert settings.call_module_rpc("memory_hub","list_quick_chat_archives",{})["ok"]
        folder=Path.home()/"source"/"fixture";folder.mkdir(parents=True)
        messages=[{"id":str(n),"role":"user","content":f"synthetic-local-{n:02}","ts":1700000000000+n*1000} for n in range(12)]
        (folder/"messages.jsonl").write_text("".join(json.dumps(x)+"\n" for x in messages))
        bin_dir=Path.home()/"bin";bin_dir.mkdir()
        for src in [REPO/"scripts/intentos-quick-chat-migrate",target/"intentos-import-redact"]:
            shutil.copy2(src,bin_dir/src.name);(bin_dir/src.name).chmod(0o755)
        cli=bin_dir/"intentos-quick-chat-migrate"
        opts=["--source",folder.parent,"--db",base/"data/memory_hub.db","--session","fixture","--project","demo"]
        plan=json.loads(subprocess.check_output([cli,"preview",*opts]))
        result=json.loads(subprocess.check_output([cli,"apply",*opts,"--confirm",plan["confirm"]]))
        assert result["added"]==12
        import gi
        gi.require_version("Gtk","4.0")
        from gi.repository import Gtk,GLib,Gio
        progress={"i":0,"error":None}
        deadline=time.monotonic()+25
        def drive():
            try:
                if time.monotonic()>deadline: raise TimeoutError(f"stage {progress['i']}")
                tops=Gtk.Window.get_toplevels()
                widgets=[w for idx in range(tops.get_n_items()) for w in walk(tops.get_item(idx))]
                buttons=[b for b in widgets if isinstance(b,Gtk.Button) and b.is_sensitive() and b.get_visible()]
                labels=[w.get_text() for w in widgets if isinstance(w,Gtk.Label)]
                i=progress["i"]
                if i==0:
                    cards=[b for b in buttons if isinstance(b,Gtk.ToggleButton) and b.has_css_class("qc-layout-card")]
                    if len(cards)!=4: return True
                    assert all(b.get_focusable() for b in cards)
                    if not any("当前默认：" in txt for txt in labels): return True
                    action=next((b for b in cards if any(isinstance(w,Gtk.Label) and w.get_text()=="悬浮输入条" for w in walk(b))),None)
                    assert action is not None
                    action.grab_focus()
                    assert action.get_focusable()
                elif i==1:
                    # Clicking a preview alone must not write preferences.
                    info=settings.call_module_rpc("config_center","get_domain",{"domain_key":"interaction_config"})["result"]["data"]
                    assert info["quick_chat_layout"] is None
                    action=next((b for b in buttons if b.get_label()=="设为默认"),None)
                elif i==2:
                    if not any("已保存并读回" in txt for txt in labels): return True
                    info=settings.call_module_rpc("config_center","get_domain",{"domain_key":"interaction_config"})["result"]["data"]
                    assert info["quick_chat_layout"]=="launcher"
                    action=next((b for b in buttons if b.get_label()=="恢复上一方式"),None)
                elif i==3:
                    if not any("已保存并读回。当前默认：原有方式" in txt for txt in labels): return True
                    info=settings.call_module_rpc("config_center","get_domain",{"domain_key":"interaction_config"})["result"]["data"]
                    assert info["quick_chat_layout"] is None
                    action=next((b for b in buttons if b.get_label()=="查看已导入归档"),None)
                elif i==4:
                    action=next((b for b in buttons if (b.get_label() or "").startswith("随问归档 · demo")),None)
                elif i==5:
                    if not any("synthetic-local-00" in v for v in labels):return True
                    action=next((b for b in buttons if b.get_label()=="下一页"),None)
                else:
                    if not any("synthetic-local-11" in v for v in labels):return True
                    assert not any("synthetic-local-00" in v for v in labels)
                    progress["i"]+=1;Gio.Application.get_default().quit();return False
                if action:
                    progress["i"]+=1
                    action.emit("clicked")
                return True
            except BaseException as e:
                progress["error"]=str(e)
                Gio.Application.get_default().quit()
                return False
        GLib.timeout_add(90,drive)
        sys.argv=["intentos-settings","--page","interaction"]
        settings.run_settings_ui(initial_page="interaction")
        assert progress["i"]==7 and not progress["error"],progress
        print("PASS: native GTK + private Wayland + actual Rust daemon + real CLI; 4 focusable layout cards, explicit save and restore, 12 synthetic messages, explicit archive open, page 1 → 2.")
    finally:
        if daemon is not None: daemon.terminate();daemon.wait(timeout=6)
        compositor.terminate();compositor.wait(timeout=6)

if __name__=="__main__":
    target=Path(sys.argv[1]).resolve()
    if len(sys.argv)==3 and sys.argv[2]=="--inside":
        inside(target)
    else:
        with tempfile.TemporaryDirectory(prefix="qc-archive-gnome-") as tmp:
            h=Path(tmp);(h/"runtime").mkdir(mode=0o700);(h/".qc-archive-fixture").touch()
            env={"PATH":"/usr/bin:/bin","HOME":tmp,"XDG_RUNTIME_DIR":str(h/"runtime"),
                 "XDG_CONFIG_HOME":str(h/"config"),"XDG_DATA_HOME":str(h/"data"),"XDG_STATE_HOME":str(h/"state"),
                 "XDG_CACHE_HOME":str(h/"cache"),"WAYLAND_DISPLAY":"qc-archive-synthetic","GDK_BACKEND":"wayland",
                 "INTENTOS_BASE_DIR":str(h/"base"),"GSETTINGS_BACKEND":"memory","GTK_A11Y":"none","LC_ALL":"C.UTF-8"}
            subprocess.run(["dbus-run-session","--","/usr/bin/python3",__file__,target,"--inside"],env=env,check=True,timeout=65)
