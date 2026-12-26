#!/usr/bin/python3
"""Actual private RPC, real candidate daemon, synthetic HTTP and ZCode CLI only."""
import http.server
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

USER="QC_IDENTITY_USER_771"
ASSISTANT="QC_IDENTITY_ASSISTANT_772"
PROJECT="QC_PROJECT_DETAIL_773"
PREF="QC_PREFERENCE_774"
STYLE="QC_PRIVATE_STYLE_775"

def scenario(binary,repo,backend):
    captures=[]
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            self.send_json({"data":[{"id":"fixture-model"}]})
        def send_json(self,payload):
            body=json.dumps(payload).encode()
            self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            joined=json.dumps(body,ensure_ascii=False)
            marks=[marker in joined for marker in (USER,ASSISTANT,PROJECT,PREF,STYLE)]
            captures.append(marks)
            self.send_json({"id":"fixture","object":"chat.completion","choices":[{"index":0,"message":{"role":"assistant","content":"fixture:"+json.dumps(marks)},"finish_reason":"stop"}]})

    with tempfile.TemporaryDirectory(prefix="intentos-personal-memory-qa-") as tmp:
        lab=Path(tmp);home=lab/"home";home.mkdir();run=lab/"run";run.mkdir(mode=0o700);base=lab/"base";base.mkdir()
        mock=home/".local/bin/zcode";mock.parent.mkdir(parents=True)
        mock.write_text(f'''#!/usr/bin/python3
import sys,json
if "--help" in sys.argv:print("--disallowed-tools --workflow-mode --attach -p");raise SystemExit(0)
if "--version" in sys.argv:print("zcode-mock 0.17.1");raise SystemExit(0)
data=sys.stdin.read()
print("fixture:"+json.dumps([m in data for m in {(USER,ASSISTANT,PROJECT,PREF,STYLE)!r}]))
''');mock.chmod(0o755)
        env={"HOME":str(home),"XDG_CONFIG_HOME":str(home/".config"),"XDG_DATA_HOME":str(home/".local/share"),"XDG_STATE_HOME":str(home/".local/state"),"XDG_CACHE_HOME":str(home/".cache"),"XDG_RUNTIME_DIR":str(run),"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","NO_PROXY":"localhost,127.0.0.1"}
        server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def start():
            p=subprocess.Popen([str(binary),"--no-web","--base-dir",str(base),"--repo-root",str(repo)],env=env,cwd=home,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            for _ in range(300):
                paths=list(base.glob("**/ui.sock"))
                if p.poll() is not None:raise RuntimeError("fixture daemon failed")
                if paths:
                    try:
                        with socket.socket(socket.AF_UNIX) as s:s.connect(str(paths[0]))
                        return p,paths[0]
                    except OSError: pass
                time.sleep(.05)
            p.terminate();p.wait();raise RuntimeError("fixture daemon unavailable")
        p,path=start()
        try:
            def rpc(method,params=None):
                req={"id":str(uuid.uuid4()),"method":method}
                if params is not None:req["params"]=params
                with socket.socket(socket.AF_UNIX) as s:
                    s.settimeout(40);s.connect(str(path));s.sendall((json.dumps(req,ensure_ascii=False)+"\n").encode());r=json.loads(s.makefile("rb").readline())
                if not r.get("ok"):raise RuntimeError(str(r.get("error")))
                return r.get("result")
            def module(domain,action,payload):
                return rpc("module_rpc",{"domain":domain,"action":action,"payload":dict(payload,home_dir=str(home),probe_remote_models=False)})
            def ask(text,sid=None,turn=None,**kw):
                return module("backend_bridge","send_quick_chat_turn",dict(session_id=sid or "ses_"+uuid.uuid4().hex,turn_id=turn or uuid.uuid4().hex,text=text,allow_broker_tools=False,force_cli=backend=="zcode",**kw))
            def remember(text,**kw):
                before=len(captures);r=ask(text,**kw)
                assert r["backend_used"]=="local-memory",r
                assert r["memory_operation"]["verified"],r
                assert before==len(captures),"explicit memory unexpectedly sent to HTTP"
                return r
            def recall(text,expected,style=False,**kw):
                r=ask(text,**kw);value=r["reply_markdown"]
                assert value.startswith("fixture:"),(backend,value)
                assert json.loads(value.split(":",1)[1])==[*expected,style],(backend,value,expected,style)
                return r
            conf={"backend":backend,"provider":"fixture-local","model":"fixture-model"}
            if backend=="openai":conf.update(base_url=f"http://127.0.0.1:{server.server_port}/v1",api_key="fixture-only")
            module("backend_bridge","set_active_backend",conf)
            assert not rpc("list_memories")
            recall("普通问候",[False,False,False,False])
            def patch(changes,expected):
                module("config_center","update_domain",{"domain_key":"memory_config","data":changes,"expected_memory_config":expected})
            patch({"assistant_prompt":STYLE},{"assistant_prompt":""})
            shared_sid="ses_style_permissions"
            recall("在同一会话写一句短评",[False]*4,sid=shared_sid)
            patch({"share_assistant_prompt":True},{"share_assistant_prompt":False})
            recall("再写一句短评",[False]*4,style=True,sid=shared_sid)
            patch({"share_assistant_prompt":False},{"share_assistant_prompt":True})
            recall("请继续",[False]*4,sid=shared_sid)
            before=len(captures)
            sid,tid="ses_memory_owner","turn_memory_origin"
            remember("请记住，我叫"+USER,sid=sid,turn=tid)
            remember("记住，你叫"+ASSISTANT)
            remember("记住项目 Alpha："+PROJECT)
            remember("记住我的偏好："+PREF)
            assert len(rpc("list_memories"))==4
            # An explicit local write is NOT a grant to send those facts.
            local=ask("我叫什么名字",sid=sid)
            assert local["backend_used"]=="local-memory" and USER in local["reply"]
            assert ask("我叫什么名字",incognito=True)["task_status"]=="failed"
            recall("请用我的名字写一个问候",[False,False,False,False],sid=sid)
            module("config_center","update_domain",{"domain_key":"memory_config","data":{"share_explicit_memories":True},"expected_memory_config":{"share_explicit_memories":False}})
            recall("今天天气如何",[False,False,False,False],sid=sid)
            recall("新会话，请做自我介绍并介绍我",[True,True,False,False])
            recall("项目 Alpha 的信息",[False,False,True,False])
            recall("查看我记住的偏好",[False,False,False,True])
            p.terminate();p.wait(timeout=8);p,path=start()
            assert len(rpc("list_memories"))==4
            recall("再次介绍我们",[True,True,False,False])
            assert remember("请记住，我叫"+USER,sid=sid,turn=tid)["memory_operation"]["verified"]
            assert len(rpc("list_memories"))==4
            try:
                r=ask("记住，我叫错误的另一个名字",sid=sid,turn=tid)
            except RuntimeError as exc:
                assert "turn_conflict" in str(exc)
            else:
                assert r["task_status"]=="failed",r
            r=ask("请记住，我叫临时名字",incognito=True)
            assert r["task_status"]=="failed"
            r=ask("请记住，我叫临时名字",sid="ephemeral_ro_fixture",privacy_policy="standard")
            assert r["task_status"]=="failed"
            r=ask("记住测试密码是假示例")
            assert r["task_status"]=="failed"
            assert len(rpc("list_memories"))==4
            remember("忘记我的名字")
            before_restart=ask("请记住，我叫"+USER,sid=sid,turn=tid)
            assert before_restart["task_status"]=="failed" and USER not in before_restart["reply"]
            p.terminate();p.wait(timeout=8);p,path=start()
            assert len(rpc("list_memories"))==3
            r=ask("请记住，我叫"+USER,sid=sid,turn=tid)
            assert r["task_status"]=="failed"
            recall("再自我介绍",[False,True,False,False])
            r=module("config_center","update_domain",{"domain_key":"memory_config","data":{"auto_save_explicit_preferences":False,"share_explicit_memories":False},"expected_memory_config":{"auto_save_explicit_preferences":True,"share_explicit_memories":True}})
            denied=ask("记住我叫关闭设置的名字")
            assert denied["task_status"]=="failed"
            recall("请用我的名字写一个问候",[False,False,False,False],sid=sid)
            assert len(rpc("list_memories"))==3
            # Previously recommended legacy settings key must not revive a
            # forgotten current name, even when sharing is enabled and a real
            # provider request explicitly asks for it.
            old=rpc("upsert_memory",{"subject":"identity.name","value":USER})["id"]
            patch({"share_explicit_memories":True},{"share_explicit_memories":False})
            r=ask("我叫什么名字")
            assert USER not in r["reply_markdown"] and "查看旧版称呼备注" in r["reply_markdown"]
            r=ask("查看旧版称呼备注")
            assert USER in r["reply_markdown"] and old in r["reply_markdown"]
            recall("请用我的名字写一行落款",[False]*4)
            patch({"auto_save_explicit_preferences":True},{"auto_save_explicit_preferences":False})
            remember("记住我叫QA_CURRENT_LOCAL_ONLY")
            rr=ask("我叫什么名字")
            assert "QA_CURRENT_LOCAL_ONLY" in rr["reply_markdown"] and USER not in rr["reply_markdown"]
            remember("忘记我的名字")
            recall("请用我的名字写一行落款",[False]*4)
            remember("忘记"+old)
            assert USER not in ask("查看旧版称呼备注")["reply_markdown"]
            print(backend,"PASS: native local receipts, stable identity, scoped project, curated preferences, restart, replay/conflict, private/read-only/secret refusal, tombstone, config switch.")
        finally:
            if p.poll() is None:p.terminate();p.wait(timeout=8)
            server.shutdown()

if __name__=="__main__":
    binary,repo=map(lambda x:Path(x).resolve(),sys.argv[1:3])
    for backend in (("openai",) if "--http-only" in sys.argv[3:] else ("openai","zcode")):scenario(binary,repo,backend)
