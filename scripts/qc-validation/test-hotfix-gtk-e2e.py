"""Real native GTK+Rust integration; all data and upstream responses are synthetic."""
import http.server,json,os,re,runpy,socket,subprocess,sys,threading,time,uuid
from pathlib import Path
assert os.environ.get("QC_HOTFIX_ISOLATED")=="1" and Path.home()==Path("/fixture/home")
repo=Path("/source");root=Path("/fixture");base=root/"core"
for p in (base/"config", root/"home/.local/share/applications"):p.mkdir(parents=True,exist_ok=True)
os.environ["INTENTOS_BASE_DIR"]=str(base)
calls=[]
queries=("QA SYNTHETIC FIRST question","QA SYNTHETIC SECOND question","QA SYNTHETIC THIRD question","QA SYNTHETIC ERROR question","QA SYNTHETIC RECOVERY question")
replies=("QA REPLY ONE visible.","QA REPLY TWO continuation.","QA REPLY THREE continuation.","QA MOCK ERROR","QA REPLY FOUR recovery.")
class Mock(http.server.BaseHTTPRequestHandler):
    protocol_version="HTTP/1.0"
    def log_message(self,*a):pass
    def answer(self,body,status=200):
        raw=json.dumps(body).encode();self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        if self.path.endswith("/models"):self.answer({"object":"list","data":[{"id":"fixture-model","object":"model"}]})
        else:self.answer({},404)
    def do_POST(self):
        q=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        msgs=q.get("messages",[])
        prompt="\n".join(str(m.get("content",""))for m in msgs if m.get("role")=="user")
        kind=max((i for i,s in enumerate(queries) if s in prompt),default=-1)
        if self.path.endswith("/chat/completions"):
            calls.append({"kind":kind,"prior_user_in_context":queries[0] in prompt,"messages":len(msgs),"stream":bool(q.get("stream"))})
            if kind==3:
                self.answer({"error":{"message":"QA MOCK ERROR synthetic upstream refused","type":"server_error"}},503);return
            if kind<0:
                self.answer({"choices":[{"message":{"role":"assistant","content":"QA auxiliary."},"finish_reason":"stop"}]});return
            if q.get("stream"):
                self.send_response(200);self.send_header("Content-Type","text/event-stream");self.end_headers()
                for piece in (replies[kind][:12], replies[kind][12:]):
                    item={"id":"qa-"+str(kind),"object":"chat.completion.chunk","model":"fixture-model","choices":[{"index":0,"delta":{"content":piece},"finish_reason":None}]}
                    self.wfile.write(("data: "+json.dumps(item)+"\n\n").encode());self.wfile.flush();time.sleep(.15)
                self.wfile.write(b'data: [DONE]\n\n');self.wfile.flush()
            else:self.answer({"id":"qa","choices":[{"index":0,"message":{"role":"assistant","content":replies[kind]},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":5}})
        else:self.answer({},404)
srv=http.server.ThreadingHTTPServer(("127.0.0.1",0),Mock);threading.Thread(target=srv.serve_forever,daemon=True).start();url=f"http://127.0.0.1:{srv.server_port}/v1"
(base/"config/quick_chat_backend.json").write_text(json.dumps({"pinned":True,"backend":"openai","provider":"default-openai","model":"fixture-model","reasoning_effort":"default","base_url":url,"updated_at":"2026-01-01T00:00:00Z"}))
os.environ["OPENAI_BASE_URL"]=url;os.environ["INTENTOS_MODEL"]="fixture-model"
# Fake credential for loopback only. Never imported from host.
os.environ["OPENAI_API_KEY"]="synthetic-local-only"
desktop=root/"home/.local/share/applications/org.intentos.QaFixture.desktop"
desktop.write_text("[Desktop Entry]\nType=Application\nName=QA Fixture Utility\nExec=/usr/bin/python3 /fixture/mark-launch.py\n")
(root/"mark-launch.py").write_text('''import gi, os
gi.require_version("Gtk","4.0")
from gi.repository import Gtk, GLib
# A real private GTK fixture, not a process-only surrogate: marker is emitted
# only after the compositor maps a native Wayland window.
assert os.environ.get("WAYLAND_DISPLAY")=="qc-wl"
app=Gtk.Application(application_id="org.intentos.QaFixture")
def activated(a):
    w=Gtk.ApplicationWindow(application=a,title="QC Map Fixture")
    def mapped(_):
        with open("/fixture/launched-marker","a") as f:f.write("once\\n")
        GLib.timeout_add(250,lambda:(a.quit(),False)[1])
    w.connect("map",mapped);w.set_child(Gtk.Label(label="Isolated QA fixture"));w.present()
app.connect("activate",activated);app.run([])
''')
log=(root/"daemon.log").open("wb")
daemon_env=dict(os.environ)
for key in ("WAYLAND_DISPLAY","DISPLAY","XDG_ACTIVATION_TOKEN","DESKTOP_STARTUP_ID"):
    daemon_env.pop(key,None)
# Real desktop UI must forward the actual local display context from this private
# compositor; the simulated systemd-started daemon has no DISPLAY/WAYLAND_DISPLAY.
daemon=subprocess.Popen(["/binary/intentosd","--repo-root",str(repo),"--base-dir",str(base),"--no-web"],stdout=log,stderr=subprocess.STDOUT,env=daemon_env)
def rpc(method,params=None,timeout=2):
    with socket.socket(socket.AF_UNIX) as c:
        c.settimeout(timeout);c.connect(str(base/"run/ui.sock"));req={"id":"qa-"+uuid.uuid4().hex,"method":method}
        if params is not None:req["params"]=params
        c.sendall((json.dumps(req)+"\n").encode());return json.loads(c.makefile("rb").readline())
def module(domain,action,payload={}):return rpc("module_rpc",{"domain":domain,"action":action,"payload":payload},timeout=12)
monitor=subprocess.Popen(["dbus-monitor","--session","type='method_call',interface='org.gtk.Notifications',member='AddNotification'","type='method_call',interface='org.freedesktop.Notifications',member='Notify'"],stdout=(root/"notifications.log").open("w"),stderr=subprocess.DEVNULL,env=os.environ)
out={"case":"native GTK widgets + real isolated displayless daemon + loopback model","steps":[],"model_requests":calls,"complete":False}
def save():
    (root/"out.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n")
try:
    end=time.monotonic()+8
    while time.monotonic()<end:
        try:
            if rpc("get_status").get("ok"):break
        except (OSError,ValueError):pass
        time.sleep(.04)
    else:raise RuntimeError("daemon not ready")
    # Normal app activation and initial workers. No monkeypatch of presentation or RPC.
    sys.path.insert(0,str(repo/"desktop/gtk-fallback"))
    import gi
    gi.require_version("Gtk","4.0")
    from gi.repository import Gtk,GLib
    app=None;step=0;start=0;deadline=time.monotonic()+35;pending=False;launch_clicked=False;launch_started=0;sid=None
    def texts(w):
        out=[]
        if not w or not w.get_mapped():return out
        if isinstance(w,Gtk.Label):out.append(w.get_text())
        if isinstance(w,Gtk.TextView):
            b=w.get_buffer();out.append(b.get_text(b.get_start_iter(),b.get_end_iter(),True))
        c=w.get_first_child()
        while c:
            out.extend(texts(c));c=c.get_next_sibling()
        return out
    def finish(err=None):
        out["error"]=err;out["complete"]=err is None;save()
        a=Gtk.Application.get_default()
        if a:a.quit()
        return False
    def tick():
        nonlocal_dummy=None
        try:
            global app,step,start,pending,deadline,launch_clicked,launch_started,sid
            app=Gtk.Application.get_default()
            if time.monotonic()>deadline:return finish("deadline at step "+str(step))
            if not app or not getattr(app,"win",None) or not app.win.get_mapped():return True
            if step==len(queries):
                surface=app.quick_surface
                if not launch_clicked:
                    if app.turn_busy:return True
                    if time.monotonic()-start<.3:return True
                    surface.apply("launcher")
                    app.input_buf.set_text("QA Fixture Utility")
                    surface.ensure_catalog()
                    app.input_view.grab_focus()
                    deadline=time.monotonic()+8;step+=1
                return True
            if step==len(queries)+1:
                surface=app.quick_surface
                out["launch_probe"]={"layout":app.layout,"compact":surface.compact,"listed_fixture":any(h.desktop_id=="org.intentos.QaFixture.desktop" for h,b in surface.listed),"catalog_fixture":any(h.desktop_id=="org.intentos.QaFixture.desktop" for h in surface.catalog.rows) if surface.catalog else False,"clicked":launch_clicked,"security":app.security_posture.get("security_mode"),"notice":surface.notice.get_label(),"flight":bool(surface.flight),"verification":bool(surface.verification)}
                save()

                if not launch_clicked:
                    for hit,btn in surface.listed:
                        if hit.desktop_id=="org.intentos.QaFixture.desktop":
                            btn.emit("clicked")
                            launch_clicked=True;launch_started=time.monotonic();deadline=launch_started+12
                            break
                else:
                    notice=surface.notice.get_tooltip_text() or surface.notice.get_label() or ""
                    marker=root/"launched-marker"
                    count=marker.read_text().count("once") if marker.is_file() else 0
                    # No fake success: the native isolated Wayland has no independently provable window identity to the daemon and may only
                    # receive a bounded request-not-verifiable outcome.
                    if not surface.flight and not surface.verification and any(x in notice for x in ("无法","未能","不能","未知","失败","未获准","不可用","未确认")):
                        out["launch"]={"notice":notice,"marker_count":count,"elapsed_ms":(time.monotonic()-launch_started)*1000,
                                       "flight":False,"verification":False,"inline_notice_visible":surface.notice.get_visible()}
                        assert count==1, "one actually mapped synthetic Wayland application expected"
                        assert not surface.notice.get_visible(),"persistent inline verification strip remained despite terminal notification"
                        assert "已核验" not in notice and "已确认" not in notice
                        time.sleep(.12)
                        return finish(None)
                return True
            if not pending:
                if app.turn_busy:return True
                # Real user input widget followed by its real clicked-signal.
                app.input_buf.set_text(queries[step])
                assert app._get_input_text()==queries[step] and app.input_view.get_mapped() and app.send_btn.get_mapped()
                app.send_btn.emit("clicked")
                pending=True;start=time.monotonic();deadline=start+30
                return True
            body="\n".join(texts(app.chat_stream))
            if not app.turn_busy and ((step!=3 and replies[step] in body) or (step==3 and len([x for x in calls if x["kind"]==3])>=1 and (("QA MOCK ERROR" in body) or ("失败" in body) or ("无法" in body) or ("未能" in body)))):
                assert app.chat_stream.get_mapped() and app.chat_scroll.get_mapped(), "chat not mapped"
                if sid is None:sid=app.session_id
                if step!=3:assert app.session_id==sid,"unexpected session replacement"
                out["steps"].append({"step":step,"reply_visible":step!=3,"error_visible":step==3,"same_session":app.session_id==sid,"elapsed_ms":(time.monotonic()-start)*1000})
                save();step+=1;pending=False;deadline=time.monotonic()+30
                if step==len(queries):
                    assert all(len([x for x in calls if x["kind"]==i])==1 for i in range(len(queries))),"one upstream request per explicit send"
                    # Same server observed prior input in the continuation context.
                    out["continuation_context_seen"]=all(any(x["kind"]==i and x["prior_user_in_context"] for x in calls) for i in (1,2,4))
                    assert out["continuation_context_seen"] and len([x for x in calls if x["kind"]==3])==1,"error turn retried or context lost"
                    return True
            return True
        except Exception as e:return finish(type(e).__name__+": "+str(e))
    GLib.timeout_add(100,tick)
    sys.argv=[str(repo/"desktop/gtk-fallback/intentos-launcher.py"),"--show","--layout=launcher"]
    try:runpy.run_path(str(repo/"desktop/gtk-fallback/intentos-launcher.py"),run_name="__main__")
    except SystemExit:pass
    if not out["complete"]:raise RuntimeError("UI scenario incomplete")
finally:
    monitor.terminate();monitor.wait(timeout=3)
    raw=(root/"notifications.log").read_text()
    out["generic_notification_received"]=any(x in raw for x in ("随问未能确认应用窗口","随问任务未完成","随问未能启动应用"))
    out["synthetic_private_text_in_notification"]=any(x in raw for x in queries)
    save();daemon.terminate()
    try:daemon.wait(timeout=3)
    except subprocess.TimeoutExpired:daemon.kill();daemon.wait()
    srv.shutdown()

if not out["generic_notification_received"] or out["synthetic_private_text_in_notification"]:raise RuntimeError("notification delivery/privacy proof incomplete")
