"""Real GTK input + Rust daemon + loopback model, synthetic history only.
The private namespace runner binds no real user HOME and unshares network.
"""
import hashlib
import http.server
import json
import os
from pathlib import Path
import runpy
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import quoteattr

assert os.environ.get("QC_RECENT_ISOLATED") == "1" and Path.home() == Path("/fixture/home")
home = Path.home()
root=Path("/fixture")
source=Path("/source")
cfg=home/".config/intentos"; cfg.mkdir(parents=True,exist_ok=True)
data=home/".local/share"; data.mkdir(parents=True,exist_ok=True)
allowed=home/"allowed"
outside=home/"outside";outside.mkdir()
sensitive=allowed/"secrets";sensitive.mkdir()
files={
    "old": allowed/"QA_OLD_FREQUENT.pdf",
    "new": allowed/"QA_NEW_OPEN.pdf",
    "mtime_only": allowed/"QA_MTIME_ONLY.pdf",
    "outside": outside/"QA_OUTSIDE.pdf",
    "word": allowed/"QA_WORD.docx",
    "private": allowed/"QA_PRIVATE.pdf",
    "secret": sensitive/"QA_SECRET.pdf",
    "cross": allowed/"cross-mount/QA_CROSS.pdf",
    "ghost": allowed/"QA_GHOST.pdf",
    "comment": allowed/"QA_COMMENT.pdf",
}
now=datetime.now(timezone.utc)
for key,p in files.items():
    if key not in {"ghost","comment"}:p.write_text("SYNTHETIC_DO_NOT_INJECT_BODY")
    if p.exists():os.utime(p, ((now-timedelta(days=1)).timestamp(),now.timestamp()))
def stamp(delta):return (now-delta).isoformat().replace("+00:00","Z")
def bookmark(k,delta,count,mime="application/pdf",private=False):
    ts=stamp(delta)
    return f'<bookmark href={quoteattr(files[k].as_uri())} visited={quoteattr(ts)} added={quoteattr(ts)} modified={quoteattr(stamp(timedelta()))}><info><metadata><mime:mime-type type={quoteattr(mime)}/><bookmark:application name="QA Reader" exec="qa %u" count="{count}" modified={quoteattr(ts)}/>{"<bookmark:private/>" if private else ""}</metadata></info></bookmark>'
raw='<xbel xmlns:mime="urn:qa:mime" xmlns:bookmark="urn:qa:bookmark">'+bookmark("old",timedelta(days=3),100)+bookmark("new",timedelta(hours=1),1)+bookmark("outside",timedelta(minutes=2),5)+bookmark("word",timedelta(hours=2),2,"application/vnd.openxmlformats-officedocument.wordprocessingml.document")+bookmark("private",timedelta(minutes=1),1,private=True)+bookmark("secret",timedelta(minutes=1),1)+bookmark("cross",timedelta(minutes=1),1)+bookmark("ghost",timedelta(hours=5),1)+'<!--'+bookmark("comment",timedelta(minutes=1),1)+'--></xbel>'
xbel=data/"recently-used.xbel";xbel.write_text(raw);xbel.chmod(0o600)
xbhash=hashlib.sha256(xbel.read_bytes()).hexdigest()
(cfg/"config.toml").write_text(f'authorized_directories=["{allowed}"]\n')
def config(enabled,all_local=False,roots=None):
    patch={"recent_file_history_enabled":enabled,"recent_file_history_all_local":all_local,
           "recent_file_history_roots":[str(allowed)] if roots is None else roots}
    old=module("config_center","get_domain",{"domain_key":"memory_config"})["data"]
    expected={k:old[k] for k in patch}
    module("config_center","update_domain",{"domain_key":"memory_config","data":patch,"expected_memory_config":expected})
    actual=module("config_center","get_domain",{"domain_key":"memory_config"})["data"]
    assert all(actual[k]==v for k,v in patch.items()),actual
    result.setdefault("history_permission_CAS",[]).append({"enabled":enabled,"all_local":all_local,"root_count":len(patch["recent_file_history_roots"]),"readback":True})
cases=[];mode="recent"
class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version="HTTP/1.0"
    def log_message(self,*a):pass
    def answer(self,data):
        raw=json.dumps(data).encode();self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):self.answer({"data":[{"id":"fixture-model","object":"model"}]})
    def do_POST(self):
        q=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        tools=[v.get("function",{}).get("name") for v in q.get("tools",[])]
        msgs=q.get("messages",[]);tm=[m for m in msgs if m.get("role")=="tool"]
        wire=json.dumps(msgs,ensure_ascii=False)
        cases.append({"mode":mode,"tool_names":tools,"tool_count":len(tm),
                      "result_flags":{k:p.name in json.dumps(tm,ensure_ascii=False)for k,p in files.items()},
                      "any_unauthorized_prompt":any(files[k].name in wire for k in ("outside","private","secret","cross","comment")),
                      "has_body":"SYNTHETIC_DO_NOT_INJECT_BODY" in wire})
        chosen=("memory_get_recently_opened_files" if "memory_get_recently_opened_files" in tools else "file_recent_opened") if mode=="recent" else "memory_get_frequent_files"
        if not tm and chosen in tools:
            self.answer({"choices":[{"index":0,"message":{"role":"assistant","content":None,"tool_calls":[{"id":"qa"+uuid.uuid4().hex,"type":"function","function":{"name":chosen,"arguments":json.dumps({"category":"pdf","limit":8})}}]},"finish_reason":"tool_calls"}]})
        else:self.answer({"choices":[{"index":0,"message":{"role":"assistant","content":"QA FIXTURE RECENT RESPONSE VISIBLE"},"finish_reason":"stop"}]})
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{server.server_port}/v1"
os.environ.update(OPENAI_BASE_URL=url,OPENAI_API_KEY="local-fixture-only",INTENTOS_MODEL="fixture-model")
(cfg/"quick_chat_backend.json").write_text(json.dumps({"pinned":True,"backend":"openai","provider":"default-openai","model":"fixture-model","reasoning_effort":"default","base_url":url,"updated_at":"2026-01-01T00:00:00Z"}))
sock=Path(os.environ["XDG_RUNTIME_DIR"])/"intentos/ui.sock"
result={};daemon=None
def rpc(method,params=None,timeout=20):
    with socket.socket(socket.AF_UNIX) as c:
        c.settimeout(timeout);c.connect(str(sock))
        req={"id":"qa-"+uuid.uuid4().hex,"method":method}
        if params is not None:req["params"]=params
        c.sendall((json.dumps(req,ensure_ascii=False)+"\n").encode())
        return json.loads(c.makefile("rb").readline())
def module(domain,action,payload):
    response=rpc("module_rpc",{"domain":domain,"action":action,"payload":payload},timeout=45)
    assert response.get("ok"), response
    return response["result"]
def history(**kwargs):return module("memory_hub","query_recently_opened_files",kwargs)
def keylist(r):
    return [next((k for k,p in files.items() if x.get("path")==str(p)),"unknown") for x in r["files"]]
def expect(name,ans,expected,status="ok"):
    actual=keylist(ans);assert ans["status"]==status and actual==expected,(name,ans)
    result[name]={"status":status,"order":actual,"count":ans["count"]}
def start():
    global daemon
    daemon=subprocess.Popen(["/binary/intentosd","--repo-root","/source","--no-web"],
                            stdout=(root/"daemon.log").open("ab"),stderr=subprocess.STDOUT)
    until=time.monotonic()+12
    while time.monotonic()<until:
        try:
            if rpc("get_status",timeout=.3).get("ok"):return
        except (OSError,ValueError):pass
        if daemon.poll() is not None:raise RuntimeError("daemon exited")
        time.sleep(.05)
    raise RuntimeError("daemon not ready")
def stop():
    global daemon
    if daemon is None:return
    daemon.terminate()
    try:daemon.wait(timeout=3)
    except subprocess.TimeoutExpired:daemon.kill();daemon.wait()
    daemon=None
def save():(root/"results.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")

try:
    start()
    expect("default_disabled",history(),[],"disabled")
    config(True,roots=[]);expect("explicit_no_scope",history(),[],"no_scope")
    config(True)
    # Exact field-based CAS must reject stale edits and a root that implicitly
    # grants all HOME metadata through the explicitly narrower directory mode.
    current=module("config_center","get_domain",{"domain_key":"memory_config"})["data"]
    stale=rpc("module_rpc",{"domain":"config_center","action":"update_domain","payload":{"domain_key":"memory_config","data":{"recent_file_history_enabled":False},"expected_memory_config":{"recent_file_history_enabled":False}}})
    assert not stale.get("ok"),stale
    for invalid in ["/",str(home),str(home.parent),"/proc"]:
        denied=rpc("module_rpc",{"domain":"config_center","action":"update_domain","payload":{"domain_key":"memory_config","data":{"recent_file_history_roots":[invalid]},"expected_memory_config":{"recent_file_history_roots":current["recent_file_history_roots"]}}})
        assert not denied.get("ok"),(invalid,denied)
    result["stale_cas_rejected"]=True;result["invalid_roots_rejected"]=4
    expect("chronological",history(),["new","word","ghost","old"])
    expect("type_pdf",history(category="pdf"),["new","ghost","old"])
    expect("time_window",history(category="pdf",opened_after=stamp(timedelta(hours=3)),opened_before=stamp(timedelta(minutes=30))),["new"])
    expect("keyword",history(query="QA_NEW"),["new"])
    expect("scope_intersection",history(scope_path=str(outside)),[],"empty")
    expect("limit",history(limit=1),["new"])
    assert history(limit=1)["matches_truncated"]
    assert not history()["verified_open"] and not history()["contents_read"]
    expect("incognito",history(incognito=True),[],"privacy_blocked")
    expect("ephemeral",history(privacy_policy="ephemeral_read_only"),[],"privacy_blocked")
    result["index_state"]=rpc("get_status")["result"]["file_index_state"]
    route=rpc("submit_intent",{"text":"最近的文件","session_id":"recent-fixture"})
    assert "file.recent_opened" in json.dumps(route) and files["new"].name in json.dumps(route),(route,)
    result["deterministic_route"]="file.recent_opened"
    # The common questions must work even with no provider and no egress consent.
    def local_question(text,**more):
        before=len(cases)
        res=module("backend_bridge","send_quick_chat_turn",dict(text=text, session_id="ses_local_history_fixture",turn_id=uuid.uuid4().hex,**more))
        assert res["backend_used"]=="local-recent-history" and len(cases)==before,res
        assert (res["task_status"]=="succeeded")== (res["history_status"] in ("ok","empty"))
        return res
    day=(now-timedelta(days=3)).astimezone().date().isoformat()
    direct=local_question(f"列出我{day}打开的 PDF 文件",force_cli=True)
    msg=direct["reply_markdown"].replace(chr(92),"")
    assert direct["history_status"]=="ok" and files["old"].name in msg
    assert all(files[k].name not in msg for k in ("new","word","mtime_only","outside","secret","private"))
    assert local_question("最近打开的 PDF",incognito=True)["history_status"]=="privacy_blocked"
    assert local_question("最近打开的 PDF",allow_broker_tools=False)["history_status"]=="chat_only"
    result["offline_user_turn"]={"correct_local_calendar_day_and_pdf":True,"excluded_mtime":True,"upstream_requests":0,"strict_and_chat_only_declined":True}
    # Model-selected tool through the actual GTK prompt sender (not direct tool calls).
    import gi
    gi.require_version("Gtk","4.0")
    from gi.repository import Gtk,GLib
    queries=["请检索我最近打开的PDF文件，列出最新文件名称。"]
    state={"sent":False,"complete":False,"start":time.monotonic()}
    def texts(w):
        out=[]
        if isinstance(w,Gtk.Label):out.append(w.get_label())
        if isinstance(w,Gtk.TextView):b=w.get_buffer();out.append(b.get_text(b.get_start_iter(),b.get_end_iter(),True))
        c=w.get_first_child()
        while c:out.extend(texts(c));c=c.get_next_sibling()
        return out
    def tick():
        app=Gtk.Application.get_default()
        try:
            if time.monotonic()-state["start"]>35:raise RuntimeError("GTK timeout")
            if not app or not getattr(app,"win",None) or not app.win.get_mapped():return True
            if not state["sent"]:
                if app.turn_busy:return True
                app.input_buf.set_text(queries[0])
                assert app.input_view.get_mapped() and app.send_btn.get_mapped()
                app.send_btn.emit("clicked");state["sent"]=True
                return True
            if app.turn_busy:return True
            rendered="\n".join(texts(app.chat_stream))
            if "QA FIXTURE RECENT RESPONSE VISIBLE" not in rendered:return True
            state["complete"]=True;app.quit();return False
        except Exception as e:
            state["error"]=str(e)
            if app:app.quit()
            return False
    GLib.timeout_add(100,tick)
    sys.argv=[str(source/"desktop/gtk-fallback/intentos-launcher.py"),"--show","--layout=launcher"]
    sys.path.insert(0,str(source/"desktop/gtk-fallback"))
    try:runpy.run_path(sys.argv[0],run_name="__main__")
    except SystemExit:pass
    result["native_gtk"]=state;result["mock_requests"]=cases;save()
    assert state["complete"],state
    assert any(x["result_flags"]["new"] and x["result_flags"]["ghost"] and x["result_flags"]["old"] and not x["result_flags"]["word"] for x in cases),cases
    assert not any(x["any_unauthorized_prompt"] or x["has_body"] for x in cases),cases
    legacy_db=data/"intentos/memory_hub.db"
    assert legacy_db.exists()
    with sqlite3.connect(legacy_db) as c:
        for key,amount in [("outside",999),("mtime_only",88)]:
            c.execute("INSERT INTO long_term_files(path,title,open_count,xbel_count,intentos_count,last_used_at,last_used_epoch,category,frecency_score) VALUES(?,?,?,0,?,?,?,'pdf',9999)",(str(files[key]),files[key].name,amount,amount,stamp(timedelta()),int(now.timestamp())))
    # High-frequency tool must be scoped as well, and the old frequent ranking
    # is deliberately different from chronological history (old=100 reports).
    begin=len(cases);mode="frequent"
    high=module("memory_hub","execute_tool",{"name":"memory_get_frequent_files","arguments":{"category":"pdf","limit":8}})
    assert keylist(high)==["old","new","ghost"],high
    result["frequent_rank"]={"order":keylist(high),"reported_counts":[x.get("recorded_count") for x in high["files"]]}
    answer=module("backend_bridge","send_quick_chat_turn",{"text":"请告诉我长期高频使用的PDF文件有哪些","session_id":"qa-frequent-new","turn_id":uuid.uuid4().hex,"incognito":False})
    result["frequent_model_roundtrip"]=cases[begin:]
    assert any(x["result_flags"]["old"] and x["result_flags"]["new"] and x["result_flags"]["ghost"] and not x["result_flags"]["word"] for x in cases[begin:]),cases[begin:]
    assert not any(x["any_unauthorized_prompt"] or x["has_body"] for x in cases[begin:]),cases[begin:]
    # Real RPC, separate session and restarted daemon; old data is not reset.
    stop();start()
    expect("restart_new_session",history(session_id="new-fixture-session",category="pdf"),["new","ghost","old"])
    config(False);expect("revocation_live",history(),[],"disabled")
    config(True,all_local=True,roots=[])
    expect("explicit_system_list",history(category="pdf"),["cross","outside","new","ghost","old"])
    # Source metadata permission does not add a file-system content scope.
    # Verify actual scoped index after authorized reindex, not just settings copy.
    assert rpc("reindex_resources").get("ok")
    idx=home/".cache/intentos/index.db"
    with sqlite3.connect("file:"+str(idx)+"?mode=ro",uri=True) as c:
        indexed=[x[0] for x in c.execute("SELECT path FROM files")]
    assert str(files["outside"]) not in indexed and str(files["cross"]) not in indexed
    result["content_index_unchanged_scope"]={"outside_indexed":False,"cross_indexed":False,"authorized_new_indexed":str(files["new"]) in indexed}
    config(True)
    # Fail safely on untrusted history container and malformed source.
    xbel.unlink();os.symlink("/fixture/home/allowed/QA_NEW_OPEN.pdf",xbel)
    expect("symlink_source",history(),[],"unavailable");xbel.unlink()
    os.mkfifo(xbel);start_time=time.monotonic()
    expect("fifo_source",history(),[],"unavailable");assert time.monotonic()-start_time<1;xbel.unlink()
    xbel.write_text("<!DOCTYPE xbel [<!ENTITY a SYSTEM 'file:///etc/passwd'>]><xbel>&a;</xbel>")
    expect("DTD_source",history(),[],"unavailable")
    xbel.write_text(raw);assert hashlib.sha256(xbel.read_bytes()).hexdigest()==xbhash
    result["xbel_restored_unchanged"]=True
    db=data/"intentos/memory_hub.db"
    if db.exists():
        with sqlite3.connect("file:"+str(db)+"?mode=ro",uri=True) as c:
            counts=dict(c.execute("SELECT path,intentos_count FROM long_term_files"))
        assert counts=={str(files["outside"]):999,str(files["mtime_only"]):88},counts
        result["legacy_counts_unchanged"]=True
        result["fabricated_intentos_open_count"]=0
    result["complete"]=True
finally:
    save();stop();server.shutdown()
print(json.dumps(result,ensure_ascii=False,indent=2))
