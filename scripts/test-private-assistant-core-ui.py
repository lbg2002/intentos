"""End-to-end native GTK + actual isolated IntentOS daemon (no model or network).
Requires a disposable sandbox mounted at /lab with marker and private HOME.
"""
import os,sys,time,runpy
from pathlib import Path
base=Path(os.environ.get("INTENTOS_BASE_DIR","/"))
if os.getenv("QC_ISOLATED_DESKTOP")!="1" or os.getenv("QC_ASSISTANT_REAL_FIXTURE")!="1" or base!=Path("/lab/base") or not (base/".fixture").is_file() or Path.home()!=Path("/lab/home"):
    sys.exit("Real-core test only in dedicated /lab fixture sandbox")
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"desktop/settings"))
from gi import require_version
require_version("Gtk","4.0")
from gi.repository import Gtk,GLib
src=runpy.run_path(str(root/"desktop/settings/intentos-settings.py"),run_name="assistant_real_core_ui")
g=src["run_settings_ui"].__globals__;rpc=g["call_module_rpc"];ui=g["call_ui_rpc"]
def spin(test,seconds=8):
    end=time.monotonic()+seconds;ctx=GLib.MainContext.default()
    while time.monotonic()<end:
        while ctx.pending():ctx.iteration(False)
        if test():return
        time.sleep(.02)
    raise AssertionError("timeout waiting for UI result")
def click(btn,test):
    btn.emit("clicked");spin(test)
def read():
    r=rpc("config_center","get_domain",{"domain_key":"memory_config"})
    assert r.get("ok"),r
    return r["result"]["data"]
def rows():
    r=ui("list_memories");assert r.get("ok"),r
    return r["result"]
def test(app,win,stack):
    assert rows()==[]
    assert read()["assistant_prompt"]==""
    win.present();stack.set_visible_child_name("memories")
    m=app._assistant_memory_card._assistant_controls
    click(m["reload"],lambda:m["state"]["loaded"])
    m["new"].emit("clicked");m["identity"].set_selected(4)
    m["buffer"].set_text("合成测试职业")
    click(m["save"],lambda:"已保存并读回" in m["status"].get_text())
    first=rows()[0];assert first["subject"]=="user.occupation" and first["value"]=="合成测试职业"
    m["list"].get_first_child().emit("clicked");m["buffer"].set_text("已更新合成职业")
    click(m["save"],lambda:not m["form"].get_visible() and "已保存并读回" in m["status"].get_text())
    assert rows()[0]["value"]=="已更新合成职业"
    stale=dict(kind="existing",id=first["id"],value=first["value"],updated_at=first["updated_at"])
    refused=ui("upsert_memory_checked",{"subject":"user.occupation","value":"不应保存","expected_memory":stale})
    assert refused.get("ok") is False and rows()[0]["value"]=="已更新合成职业"
    m["list"].get_first_child().emit("clicked");m["forget"].emit("clicked")
    click(m["confirm"],lambda:"已忘记并读回" in m["status"].get_text())
    assert rows()==[]
    sh=app._assistant_memory_share
    click(sh["reload"],lambda:"已读取" in sh["status"].get_text())
    assert not sh["share"].get_active()
    sh["share"].set_active(True);click(sh["save"],lambda:"已保存并读回" in sh["status"].get_text() and read()["share_explicit_memories"] is True)
    sh["share"].set_active(False);click(sh["save"],lambda:"已保存并读回" in sh["status"].get_text() and not read()["share_explicit_memories"])
    assert read()["share_explicit_memories"] is False
    stack.set_visible_child_name("interaction");app._assistant_prompts_expander.set_expanded(True)
    p=app._assistant_prompts_card._assistant_controls
    click(p["reload"],lambda:p["area"].get_visible())
    p["persona"].set_text("合成：回答清晰、简洁。")
    click(p["persona_save"],lambda:"已保存并读回" in p["status"].get_text())
    assert read()["assistant_prompt"]=="合成：回答清晰、简洁。" and not read()["share_assistant_prompt"]
    p["share_prompt"].set_active(True);click(p["persona_save"],lambda:"已保存并读回" in p["status"].get_text() and read()["share_assistant_prompt"] is True)
    p["share_prompt"].set_active(False);click(p["persona_save"],lambda:"已保存并读回" in p["status"].get_text() and read()["share_assistant_prompt"] is False)
    p["list"].get_first_child().emit("clicked");p["delete"].emit("clicked")
    click(p["confirm"],lambda:"已保存并读回" in p["status"].get_text() and not p["form"].get_visible())
    assert len(read()["quick_prompts"])==11
    p["new"].emit("clicked");p["name"].set_text("合成快捷提示");p["slash"].set_text("/fixture");p["template"].set_text("合成草稿：\n")
    click(p["save"],lambda:"已保存并读回" in p["status"].get_text() and not p["form"].get_visible())
    assert read()["quick_prompts"][-1]["slash"]=="/fixture"
    stale=rpc("config_center","update_domain",{"domain_key":"memory_config","data":{"assistant_prompt":"覆盖测试"},"expected_memory_config":{"assistant_prompt":""}})
    assert stale.get("ok") is False and read()["assistant_prompt"]=="合成：回答清晰、简洁。"
    print("real core + GTK: checked memory create/edit/stale rejection/forget, explicit memory usage CAS, real personal prompt/template persistence and stale config rejection passed")
sys.exit(src["run_settings_ui"](smoke_ui=True,inspect_ui=test))
