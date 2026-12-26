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

USER="HISTORY_PRIVATE_NAME_14"
ASSISTANT="HISTORY_PUBLIC_ORDINARY_25"
PROJECT="HISTORY_LEGACY_ARCHIVE_36"
PREF="HISTORY_RETURNED_IN_REPLY_47"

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
            marks=[marker in joined for marker in (USER,ASSISTANT,PROJECT,PREF)]
            captures.append(marks)
            messages=body.get("messages",[])
            last_q=next((m.get("content") for m in reversed(messages) if m.get("role")=="user"),None)
            if last_q=="合成目录工具测试" and body.get("tools"):
                if messages[-1].get("role")!="tool":
                    self.send_json({"id":"fixture","object":"chat.completion","choices":[{"index":0,"message":{"role":"assistant","content":"","tool_calls":[{"id":"fixture1","type":"function","function":{"name":"capability_search","arguments":json.dumps({"query":"volume","limit":1})}}]},"finish_reason":"tool_calls"}]});return
                content="本地工具合成回执 "+PREF
            else:
                content="fixture:"+json.dumps(marks)+(" "+PREF if marks[0] else "")
            self.send_json({"id":"fixture","object":"chat.completion","choices":[{"index":0,"message":{"role":"assistant","content":content},"finish_reason":"stop"}]})

    with tempfile.TemporaryDirectory(prefix="intentos-personal-memory-qa-") as tmp:
        lab=Path(tmp);home=lab/"home";home.mkdir();run=lab/"run";run.mkdir(mode=0o700);base=lab/"base";base.mkdir()
        mock=home/".local/bin/zcode";mock.parent.mkdir(parents=True)
        mock.write_text(f'''#!/usr/bin/python3
import sys,json
if "--help" in sys.argv:print("--disallowed-tools --workflow-mode --attach -p");raise SystemExit(0)
if "--version" in sys.argv:print("zcode-mock 0.17.1");raise SystemExit(0)
data=sys.stdin.read()
marks=[m in data for m in {(USER,ASSISTANT,PROJECT,PREF)!r}]
print("fixture:"+json.dumps(marks)+(" "+{PREF!r} if marks[0] else ""))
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
            sid="ses_provenance_probe"
            def select(kind,route="v1"):
                nonlocal backend
                backend=kind
                conf={"backend":backend,"provider":"fixture-local","model":"fixture-model"}
                if backend=="openai":conf.update(base_url=f"http://127.0.0.1:{server.server_port}/{route}",api_key="fixture-only")
                module("backend_bridge","set_active_backend",conf)
            def check(q,want):
                reply=ask(q,sid=sid)["reply_markdown"]
                assert reply.startswith("fixture:"),(backend,q,reply)
                got=json.JSONDecoder().raw_decode(reply.split(":",1)[1])[0]
                assert got==want,(backend,q,got,want)
                return reply
            def share(old,new):
                module("config_center","update_domain",{"domain_key":"memory_config","data":{"share_explicit_memories":new},"expected_memory_config":{"share_explicit_memories":old}})
            initial_backend=backend
            select(backend)
            # An archived turn, including the actual assistant reply, remains available
            # locally but never earns an outbound provenance receipt.
            module("memory_hub","record_conversation_turn",{"session_id":sid,"turn_id":"archive-fixture","user_text":"local history only","assistant_text":PROJECT})
            archive=module("memory_hub","get_session",{"session_id":sid})
            assert PROJECT in json.dumps(archive)
            check("普通开场",[False]*4)
            check("请复述这个公开测试标记："+ASSISTANT,[False,True,False,False])
            check("继续这个普通对话",[False,True,False,False])
            assert ask("请记住，我叫"+USER,sid=sid)["memory_operation"]["verified"]
            share(False,True)
            reply=check("请用我的名字写一个问候",[True,True,False,False])
            assert PREF in reply
            share(True,False)
            check("继续这个普通对话",[False]*4)
            assert PREF in json.dumps(module("memory_hub","get_session",{"session_id":sid}))
            # A different exact route gets neither a personal answer nor a direct
            # user-supplied ordinary turn that was sent to another recipient.
            check("普通对话："+ASSISTANT,[False,True,False,False])
            if "--http-only" in sys.argv[3:]:
                select("openai", route="v2")
            else:
                select("zcode" if backend=="openai" else "openai")
            check("普通问候",[False]*4)
            p.terminate();p.wait(timeout=8);p,path=start()
            check("普通问候",[False]*4)
            assert PREF in json.dumps(module("memory_hub","get_session",{"session_id":sid}))
            # Directory authorization and history metadata do not imply an
            # independent read of document contents. This private daemon has no
            # file.read capability registered; keep the local UI explicit.
            content_dir=home/"fixture-content"; content_dir.mkdir()
            content_file=content_dir/"single.md"; content_file.write_text("SINGLE_FIXTURE_ONLY")
            rpc("update_authorized_directories",{"directories":[str(content_dir)]})
            restricted=module("memory_hub","inspect_document",{"path":str(content_file)})
            assert restricted["status"]=="content_permission_required" and "SINGLE_FIXTURE_ONLY" not in json.dumps(restricted),restricted
            if backend=="openai":
                tool_result=module("backend_bridge","send_quick_chat_turn",{"session_id":sid,"turn_id":uuid.uuid4().hex,"text":"合成目录工具测试","allow_broker_tools":True,"force_cli":False})
                assert PREF in tool_result["reply_markdown"] and tool_result["tool_steps"],tool_result
                check("普通问候",[False]*4)
            print(initial_backend, "PASS: public same-route continuity; scoped memory and literal assistant echo withheld after revocation; recipient switch; preserved archive; restart.")
        finally:
            if p.poll() is None:p.terminate();p.wait(timeout=8)
            server.shutdown()

if __name__=="__main__":
    binary,repo=map(lambda x:Path(x).resolve(),sys.argv[1:3])
    for backend in (("openai",) if "--http-only" in sys.argv[3:] else ("openai","zcode")):scenario(binary,repo,backend)
