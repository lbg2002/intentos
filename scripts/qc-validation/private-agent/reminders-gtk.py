"""Exercise the installed GTK panel (not its mocked handlers) in a fresh HOME/daemon."""
import os,sys,time,runpy,sqlite3,uuid,json,statistics
from datetime import datetime
from pathlib import Path
assert os.getenv('QC_ASSISTANT_REAL_FIXTURE')=='1' and Path.home()==Path('/lab/home') and Path('/proc/1/comm').read_text().strip()=='bwrap'
sys.path.insert(0,'/source/desktop/settings')
from gi import require_version
require_version('Gtk','4.0')
from gi.repository import Gtk,GLib
src=runpy.run_path('/source/desktop/settings/intentos-settings.py',run_name='qa_reminders_native')
rpc=src['call_module_rpc']
def children(node):
 yield node
 ch=node.get_first_child()
 while ch:
  yield from children(ch)
  ch=ch.get_next_sibling()
def button(root,name):return next(w for w in children(root) if isinstance(w,Gtk.Button) and w.get_label()==name)
def spin(test,sec=6):
 ctx=GLib.MainContext.default();end=time.monotonic()+sec
 while time.monotonic()<end:
  while ctx.pending():ctx.iteration(False)
  if test():return
  time.sleep(.03)
 raise AssertionError('fixture timing')
def rows():return rpc('execution_hub','reminder_list',{})['result']['reminders']
def test(app,win,stack):
 win.present();stack.set_visible_child_name('automation')
 page=stack.get_visible_child()
 header=next(w for w in children(page) if isinstance(w,Gtk.Label) and w.get_label()=='本地提醒')
 card=header.get_parent()
 entry=next(w for w in children(card) if isinstance(w,Gtk.Entry) and w.get_placeholder_text()=='提醒事项')
 # The explicit timestamp stays available, but no deadline is pre-filled at startup.
 when=next(w for w in children(card) if isinstance(w,Gtk.DropDown) and w.get_model().get_string(0)=='5 分钟后')
 stamp=next(w for w in children(card) if isinstance(w,Gtk.Entry) and 'T09:30' in (w.get_placeholder_text() or ''))
 assert not stamp.get_visible() and stamp.get_text()==''
 when.set_selected(3);assert stamp.get_visible()
 stamp.set_text('invalid');entry.set_text('QA_NATIVE_LOCAL_ONLY');button(card,'新建提醒').emit('clicked')
 assert rows()==[] and not any(w.get_visible() for w in Gtk.Window.get_toplevels() if w.get_title()=='确认本地提醒操作')
 when.set_selected(1);start_due=time.time()
 entry.set_text('QA_NATIVE_LOCAL_ONLY')
 assert rows()==[]
 button(card,'新建提醒').emit('clicked')
 def modal():
  return next((w for w in Gtk.Window.get_toplevels() if w.get_title()=='确认本地提醒操作' and w.get_visible()),None)
 spin(modal);assert rows()==[]
 button(modal(),'返回').emit('clicked');spin(lambda:not modal());assert rows()==[]
 button(card,'新建提醒').emit('clicked');spin(modal);button(modal(),'确认').emit('clicked')
 def state(label=None):
  if not card.get_sensitive():return False
  rr=rows()
  return (label is None and rr==[]) or (label is not None and len(rr)==1 and rr[0]['status']==label and rr[0]['title']=='QA_NATIVE_LOCAL_ONLY')
 spin(lambda:state('pending'))
 deadline=datetime.fromisoformat(rows()[0]['due_at']).timestamp()
 assert start_due+898 <= deadline <= time.time()+901
 button(card,'暂停').emit('clicked');spin(lambda:state('paused'))
 button(card,'恢复').emit('clicked');spin(lambda:state('pending'))
 button(card,'取消').emit('clicked');spin(modal);assert rows()[0]['status']=='pending'
 button(modal(),'确认').emit('clicked');spin(lambda:state('cancelled'))
 button(card,'删除').emit('clicked');spin(modal);button(modal(),'确认').emit('clicked');spin(lambda:state(None))
 # Seed only this disposable database; completed rows never deliver notifications.
 db_path='/lab/base/data/state.db'
 with sqlite3.connect(db_path) as db:
  db.executemany("INSERT INTO local_reminders_v1 (id,title,due,channel,status,created) VALUES(?,?,?,'desktop','completed',?)",
      [(str(uuid.UUID(int=i+1)),f"SYNTH_PAGED_{i:04}",1700000000+i,1690000000) for i in range(1000)])
 def call(args):return rpc('execution_hub','reminder_list',args)
 page=call({'limit':20,'offset':980})['result']
 assert page['total']==1000 and page['offset']==980 and len(page['reminders'])==20
 assert [r['title'] for r in page['reminders']]==[f'SYNTH_PAGED_{i:04}' for i in range(980,1000)]
 for bad in [{'limit':0},{'limit':101},{'offset':1001},{'offset':-1},{'limit':'20'},
             {'limit':20,'incognito':True},{'limit':20,'incognito':'unknown'},{'limit':20,'session_id':7},
             {'limit':20,'privacy_policy':'ephemeral_read_only'}]:
  assert not call(bad)['ok'],bad
 button(card,'刷新提醒').emit('clicked')
 labels=lambda:{w.get_label() for w in children(card) if isinstance(w,Gtk.Label)}
 spin(lambda:'1–20 / 1000' in labels())
 assert 'SYNTH_PAGED_0000' in labels() and 'SYNTH_PAGED_0020' not in labels()
 button(card,'下一页').emit('clicked');spin(lambda:'21–40 / 1000' in labels())
 assert 'SYNTH_PAGED_0020' in labels() and 'SYNTH_PAGED_0000' not in labels()
 button(card,'上一页').emit('clicked');spin(lambda:'1–20 / 1000' in labels())
 # Compare identical daemon, fixture, connection helper, warm caches. Interleave requests.
 samples={'legacy':[],'paged':[]};sizes={}
 for _ in range(12):
  for key,args in [('legacy',{}),('paged',{'limit':20,'offset':0})]:
   t=time.perf_counter_ns();res=call(args);samples[key].append((time.perf_counter_ns()-t)/1e6)
   assert res['ok']
   sizes[key]=len(json.dumps(res['result'],ensure_ascii=False,separators=(',',':')).encode())
 assert sizes['paged']<sizes['legacy']/25
 print('PAGED_BENCH',json.dumps({'rows':1000,'page':20,'n':12,'json_body_bytes':sizes,'p50_ms':{k:round(statistics.median(v),3) for k,v in samples.items()}}))
 with sqlite3.connect(db_path) as db: db.execute("DELETE FROM local_reminders_v1 WHERE due>=1700000003")
 last=call({'limit':20,'offset':980})['result']
 assert last['offset']==0 and last['total']==3 and len(last['reminders'])==3
 print('PASS native pagination 1→2→1, concurrent shrink clamp, strict/invalid rejected, click-relative +15m and invalid absolute no-write.')
 print('PASS native GTK create (dismiss => no write), confirm => real DB readback, pause/resume, cancel confirm, delete confirm. No real bus or scheduled delivery.')
sys.exit(src['run_settings_ui'](smoke_ui=True,inspect_ui=test))
