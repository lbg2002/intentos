"""Native GTK UI regression with a synthetic local configuration/memory/history core.
Requires isolated display + HOME; fixture never reads the real system history.
"""
import os,sys,time,runpy,copy,sqlite3,json
from pathlib import Path
if os.getenv("QC_ISOLATED_DESKTOP")!="1" or not os.getenv("INTENTOS_BASE_DIR"):
    sys.exit("Isolated desktop required")
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/"desktop/settings"))
from gi import require_version
require_version("Gtk","4.0")
from gi.repository import Gtk,GLib
from private_assistant_views import config_write,ViewError,memory_subject,review_prompt_candidate
src=runpy.run_path(str(root/"desktop/settings/intentos-settings.py"),run_name="assistant_ui_test")
backend=src["run_settings_ui"].__globals__
# Only an artificial already-imported archive candidate. Exact review must not
# consult old extension GSettings or any other project's record.
db=Path(os.environ["INTENTOS_BASE_DIR"])/"data"/"memory_hub.db"
db.parent.mkdir(parents=True,exist_ok=True);db.parent.chmod(0o700)
with sqlite3.connect(db) as con:
    for tbl in ("chat_sessions","chat_messages","schema_meta","qc_archive_sessions","qc_archive_messages"):
        con.execute(f"CREATE TABLE {tbl} (id TEXT)")
    con.execute("CREATE TABLE qc_pref_candidates(project TEXT,category TEXT,value TEXT,batch TEXT)")
    for project,label in (("fixture-project","已导入合成模板"),("other-project","其他项目不能显示")):
        template=json.dumps([dict(label=label,slash="/imported",prompt="合成候选内容：\n")],ensure_ascii=False)
        con.execute("INSERT INTO qc_pref_candidates VALUES (?,?,?,?)",(project,"prompts",json.dumps({"quick-prompts-json":template}),"fixture-batch"))

cfg={"share_assistant_prompt":False,"assistant_prompt":"","quick_prompts":None,"share_explicit_memories":True,"recent_file_history_enabled":False,
    "recent_file_history_all_local":False,"recent_file_history_roots":[]}
mem=[];calls=[];marker=[0]
def ok(result):return {"ok":True,"result":copy.deepcopy(result)}
def rpc(domain,method,payload=None,**kw):
    payload=payload or {};calls.append((domain,method,copy.deepcopy(payload)))
    if domain=="config_center" and payload.get("domain_key")=="memory_config":
        if method=="get_domain":return ok({"data":cfg})
        if method=="update_domain":
            expected=payload.get("expected_memory_config",{})
            assert expected.keys()==payload["data"].keys()
            if any(cfg[k]!=v for k,v in expected.items()):return {"ok":False}
            cfg.update(copy.deepcopy(payload["data"]));return ok({"saved":True})
    if domain=="memory_hub" and method=="query_recently_opened_files":
        if not cfg["recent_file_history_enabled"]:return ok({"status":"disabled","files":[]})
        assert payload["category"]=="pdf" and payload["opened_after"]=="2026-12-23" and payload["opened_before"]=="2026-12-25" and payload["scope_path"]=="/synthetic/work"
        return ok({"status":"ok","files":[{"title":"合成报告.pdf","path":"/synthetic/work/合成报告.pdf","source":"ubuntu_xbel_recorded","last_recorded_at":"2026-12-24T08:00:00+08:00"},
             {"title":"合成确认记录.pdf","path":"/synthetic/work/合成确认记录.pdf","source":"intentos_confirmed_open","last_recorded_at":"2026-12-24T09:00:00+08:00"}],"may_be_incomplete":True})
    return {"ok":False}
def ui(method,payload=None,**kw):
    payload=payload or {};calls.append(("ui",method,copy.deepcopy(payload)))
    if method=="list_memories":return ok(mem)
    if method=="upsert_memory_checked":
        marker[0]+=1
        current=next((x for x in mem if x["subject"]==payload["subject"]),None)
        expected=payload["expected_memory"]
        assert expected==({"kind":"existing",**{k:current[k] for k in ("id","updated_at","value")}} if current else {"kind":"absent"})
        if not current:
            current={"id":"fixture-"+str(marker[0]),"subject":payload["subject"],"source":"用户明确填写"};mem.append(current)
        current.update(value=payload["value"],updated_at=str(marker[0]))
        return ok(current)
    if method=="delete_memory_checked":
        hit=next((x for x in mem if x["id"]==payload["id"]),None)
        if hit:
            assert payload["expected_memory"]=={"kind":"existing",**{k:hit[k] for k in ("id","updated_at","value")}}
            mem.remove(hit)
        return ok({"id":payload["id"],"deleted":bool(hit)})
    return {"ok":False}
db.chmod(0o600)
backend["call_ui_rpc"]=ui;backend["call_module_rpc"]=rpc
def wait(test=lambda:True,seconds=3):
    end=time.monotonic()+seconds;ctx=GLib.MainContext.default()
    while time.monotonic()<end:
        while ctx.pending():ctx.iteration(False)
        if test():return
        time.sleep(.012)
    raise AssertionError("condition not met")
def click(btn,when):
    btn.emit("clicked");wait(when)
def paint(app,win,name):
    if not os.environ.get("QC_SHOTS"):return
    wait(lambda:win.get_mapped() and win.get_width()>0);time.sleep(.2);wait()
    pic=Gtk.WidgetPaintable.new(win);snap=Gtk.Snapshot.new();pic.snapshot(snap,win.get_width(),win.get_height());node=snap.to_node()
    if node:win.get_renderer().render_texture(node).save_to_png(str(Path(os.environ["QC_SHOTS"])/name))
def proof(app,win,stack):
    assert not any(x[0]=="ui" and x[1]=="list_memories" or x[1]=="query_recently_opened_files" for x in calls)
    win.set_default_size(1040,760);win.present()
    stack.set_visible_child_name("memories");m=app._assistant_memory_card._assistant_controls
    click(m["reload"],lambda:m["state"]["loaded"])
    for i,(tag,val) in enumerate((("","合成称呼"),("editor","合成编辑器"),("LensFlow.目标","合成项目"),("theme","合成事实"))):
        m["new"].emit("clicked");m["category"].set_selected(i)
        if tag:m["subject"].set_text(tag)
        m["buffer"].set_text(val);click(m["save"],lambda:len(mem)==i+1 and "读回" in m["status"].get_text())
    assert {x["subject"] for x in mem}=={"user.name","preference.editor","project.LensFlow.目标","fact.theme"}
    app._apply_theme(False);paint(app,win,"memory-dark.png")
    app._apply_theme(True);paint(app,win,"memory-light.png")
    m["filter"].set_selected(2);first=m["list"].get_first_child();first.emit("clicked")
    assert m["form"].get_visible() and m["subject"].get_text()=="preference.editor"
    m["buffer"].set_text("已改合成编辑器");click(m["save"],lambda:"已保存并读回" in m["status"].get_text() and not m["form"].get_visible())
    assert next(x for x in mem if x["subject"]=="preference.editor")["value"]=="已改合成编辑器"
    m["list"].get_first_child().emit("clicked");m["forget"].emit("clicked");assert len(mem)==4
    click(m["confirm"],lambda:len(mem)==3 and "已忘记" in m["status"].get_text())
    sh=app._assistant_memory_share
    click(sh["reload"],lambda:"已读取" in sh["status"].get_text());sh["share"].set_active(False)
    click(sh["save"],lambda:cfg["share_explicit_memories"] is False and "读回" in sh["status"].get_text())
    stack.set_visible_child_name("resources");r=app._assistant_recent_card._assistant_controls
    click(r["reload"],lambda:"已读取" in r["status"].get_text())
    r["query"].emit("clicked");assert not any(x[1]=="query_recently_opened_files" for x in calls)
    r["enabled"].set_active(True);r["roots"].set_text("/synthetic/work")
    click(r["save"],lambda:cfg["recent_file_history_enabled"] and "读回" in r["status"].get_text())
    r["category"].set_selected(2);r["after"].set_text("2026-12-23");r["before"].set_text("2026-12-25");r["scope"].set_text("/synthetic/work")
    click(r["query"],lambda:r["records"].get_first_child() is not None)
    assert "不完整" in r["status"].get_text()
    paint(app,win,"recent-filter.png")
    r["enabled"].set_active(False);click(r["save"],lambda:not cfg["recent_file_history_enabled"] and r["records"].get_first_child() is None)
    stack.set_visible_child_name("interaction");app._assistant_prompts_expander.set_expanded(True);p=app._assistant_prompts_card._assistant_controls
    click(p["reload"],lambda:p["area"].get_visible())
    p["persona"].set_text("合成：回答清晰简洁。")
    click(p["persona_save"],lambda:cfg["assistant_prompt"]=="合成：回答清晰简洁。" and "读回" in p["status"].get_text())
    # All 12 default templates; remove one deliberately, then add a personal template.
    p["list"].get_first_child().emit("clicked");p["delete"].emit("clicked")
    assert cfg["quick_prompts"] is None
    click(p["confirm"],lambda:isinstance(cfg["quick_prompts"],list) and len(cfg["quick_prompts"])==11 and "读回" in p["status"].get_text())
    p["new"].emit("clicked");p["name"].set_text("合成模板");p["slash"].set_text("/fixture");p["template"].set_text("合成内容：\n")
    click(p["save"],lambda:len(cfg["quick_prompts"])==12 and cfg["quick_prompts"][-1]["slash"]=="/fixture")
    p["candidate_expander"].set_expanded(True);p["project"].set_text("fixture-project")
    click(p["candidate_read"],lambda:p["state"]["candidates"] is not None)
    assert p["state"]["candidates"][0]["label"]=="已导入合成模板"
    assert len(cfg["quick_prompts"])==12
    p["candidate_apply"].emit("clicked");assert len(cfg["quick_prompts"])==12
    click(p["confirm"],lambda:len(cfg["quick_prompts"])==1 and cfg["quick_prompts"][0]["label"]=="已导入合成模板")
    p["candidate_expander"].set_expanded(False)
    # Explicit selection and user confirmation, no implicit activation.
    win.set_default_size(1040,760)
    paint(app,win,"prompt-settings.png")
    p["reset"].emit("clicked");assert cfg["quick_prompts"] is not None
    click(p["confirm"],lambda:cfg["quick_prompts"] is None and "读回" in p["status"].get_text())
    try:config_write(rpc,{"assistant_prompt":"stale"},{"assistant_prompt":"overwrite"})
    except ViewError:pass
    else:raise AssertionError("stale CAS accepted")
    assert cfg["assistant_prompt"]=="合成：回答清晰简洁。"
    assert not app.css_errors,app.css_errors
    print("native GTK: four memory categories, explicit read/write/update/forget, policy CAS, history deny/authorize/filter/revoke, personal prompt and template CRUD passed")
sys.exit(src["run_settings_ui"](smoke_ui=True,inspect_ui=proof))
