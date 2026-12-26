from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
STAGES=("QA_LEGACY_PHASE","QA_CURRENT","QA_LEGACY_LANG")
import sys,os,json,uuid,time,socket,subprocess,threading,signal
home=Path('/lab/home');base=Path('/lab/base');captures=[]
assert Path.home()==home and Path('/proc/1/comm').read_text().strip()=='bwrap'
a,b='QA_OWNER_VARIANT_A9','QA_OWNER_VARIANT_B8'
class Receiver(BaseHTTPRequestHandler):
 def log_message(self,*v):pass
 def ans(self,obj):
  raw=json.dumps(obj).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
 def do_GET(self):self.ans({'data':[{'id':'fixture-only'}]})
 def do_POST(self):
  o=json.loads(self.rfile.read(int(self.headers['Content-Length'])));txt=json.dumps(o,ensure_ascii=False)
  captures.append([m in txt for m in (a,b)])
  self.ans({'choices':[{'index':0,'message':{'role':'assistant','content':'fixture:'+json.dumps([v in txt for v in STAGES])},'finish_reason':'stop'}]})
srv=ThreadingHTTPServer(('127.0.0.1',0),Receiver);threading.Thread(target=srv.serve_forever,daemon=True).start()
f=home/'.local/bin/zcode';f.parent.mkdir(parents=True);f.write_text('''#!/usr/bin/python3
import sys,json
if "--help" in sys.argv: print("--disallowed-tools --workflow-mode --attach -p");raise SystemExit(0)
if "--version" in sys.argv: print("zcode-mock 0.17.1");raise SystemExit(0)
p=sys.stdin.read();print("fixture:"+json.dumps([m in p for m in ("QA_LEGACY_PHASE","QA_CURRENT","QA_LEGACY_LANG")]))
''');f.chmod(0o700)
def start(program="/candidate/intentosd"):
 global proc,ctrl
 proc=subprocess.Popen([program,'--no-web','--base-dir',str(base),'--repo-root','/source'],cwd=home,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 ctrl=base/'run/ui.sock'
 for _ in range(150):
  assert proc.poll() is None
  try:
   with socket.socket(socket.AF_UNIX) as s:s.connect(str(ctrl))
   return
  except OSError:time.sleep(.05)
 raise RuntimeError('daemon readiness')
def restart(program, new_base=None):
 global base
 proc.terminate();proc.wait(10)
 if new_base:
  base=Path('/lab')/new_base;base.mkdir(mode=0o700)
 start(program)
def rpc(op,params=None):
 req={'method':op,'id':uuid.uuid4().hex}
 if params is not None:req['params']=params
 with socket.socket(socket.AF_UNIX) as s:
  s.settimeout(25);s.connect(str(ctrl));s.sendall((json.dumps(req,ensure_ascii=False)+'\n').encode());obj=json.loads(s.makefile('rb').readline())
 assert obj.get('ok'),str(obj)[:400]
 return obj['result']
def mod(d,act,data):return rpc('module_rpc',{'domain':d,'action':act,'payload':dict(data,home_dir=str(home),probe_remote_models=False)})
def ask(t):return mod('backend_bridge','send_quick_chat_turn',{'session_id':'qa_'+uuid.uuid4().hex,'turn_id':uuid.uuid4().hex,'text':t,'allow_broker_tools':False})
def set_backend(v):
 if "http-only" in sys.argv[2:]: v="openai"
 conf={'backend':v,'provider':'fixture-local','model':'fixture-only'}
 if v=='openai':conf.update(base_url='http://127.0.0.1:'+str(srv.server_port)+'/v1',api_key='fixture-only')
 mod('backend_bridge','set_active_backend',conf)
def memory():return {r['subject']:r['value'] for r in rpc('list_memories')}
def assert_local(q,yes=None,no=None):
 n=len(captures);r=ask(q);msg=r.get('reply_markdown','')
 if yes is not None:assert yes in msg,('expected local recall',q,r.get('backend_used'),msg)
 if no is not None:assert no not in msg
 assert len(captures)==n,('unexpected HTTP egress',q,r.get('backend_used'))
 return r
start()
try:
 set_backend('zcode')
 cfg=mod('config_center','get_domain',{'domain_key':'memory_config'})['data']
 assert cfg['share_explicit_memories'] is False,'missing field must not opt in'
 assert ask('请记住，我叫'+a)['memory_operation']['verified']
 assert memory()=={'user.name':a}
 proc.terminate();proc.wait(10);start()
 set_backend('openai')
 assert_local('我叫什么名字？',a)
 assert captures==[]
 assert ask('记住，我叫'+b)['memory_operation']['verified']
 assert memory()=={'user.name':b}
 proc.terminate();proc.wait(10);start()
 set_backend('zcode')
 assert_local('我叫什么名字？',b,a)
 assert ask('忘记我的名字')['memory_operation']['verified'];assert memory()=={}
 proc.terminate();proc.wait(10);start()
 set_backend('openai')
 rr=assert_local('我叫什么名字？',None,b)
 assert a not in rr.get('reply_markdown','')
 assert not captures,('unexpected calls',captures)
 if len(sys.argv)>1 and sys.argv[1] in ('scoped','baseline-scoped'):
  import runpy
  runpy.run_path('/lab/scoped-memory.py',init_globals=dict(globals()))
 print('PASS: one DB, three restarts, HTTP-selected local deterministic recall, replace, forget and no HTTP request.' if 'http-only' in sys.argv[2:] else 'PASS: one DB, three restarts, cross ZCode→HTTP→ZCode→HTTP, fresh session each turn, default-local recall, replace, forget and no HTTP request.')
finally:
 if proc.poll() is None:proc.terminate();proc.wait(8)
 srv.shutdown()
