import os,sys,time,runpy
from pathlib import Path
assert os.getenv('QC_ASSISTANT_REAL_FIXTURE')=='1' and Path.home()==Path('/lab/home')
assert Path('/lab/base/.fixture').is_file() and Path('/old/SOURCE_COMMIT').read_text().strip() in ('d60b0051ee756075c96d4edbea663b00aca61011','27e44e86807aba9450e2f7f1fb2fe489ff096f00')
assert Path('/proc/1/comm').read_text().strip()=='bwrap'
import gi
gi.require_version('Gtk','4.0')
from gi.repository import Gtk,GLib
qt=Path('/old/desktop/gtk-fallback')
sys.path.insert(0,str(qt))
def subtree(w):
 yield w
 ch=w.get_first_child()
 while ch:
  yield from subtree(ch);ch=ch.get_next_sibling()
def val(w):
 if isinstance(w,Gtk.Label):return w.get_text()
 if isinstance(w,Gtk.TextView):
  b=w.get_buffer();return b.get_text(b.get_start_iter(),b.get_end_iter(),True)
 return ''
state={'i':0,'sent':False,'deadline':time.monotonic()+60,'done':False}
def tick():
 app=Gtk.Application.get_default()
 try:
  assert time.monotonic()<state['deadline'],('timeout',state['i'])
  if not app or not getattr(app,'win',None) or app.turn_busy:return True
  if not state.get('hidden'):
   if not app.win.get_mapped():return True
   app.input_buf.set_text('SYNTHETIC_UNSENT_QA_871');app.win.set_visible(False);state['hidden']=True;Path('/lab/old-hidden').touch();return True
  if not state.get('resumed'):
   if not Path('/lab/new-ready').exists():return True
   assert not app.win.get_visible() and app._get_input_text()=='SYNTHETIC_UNSENT_QA_871'
   print('PASS old launcher retained synthetic unsent draft, hidden and same PID across daemon replacement and parallel new Settings',flush=True)
   import json,socket,uuid
   from datetime import datetime,timezone
   home=Path.home(); allowed=home/'Synthetic';allowed.mkdir()
   data=Path('/lab/base')
   target=allowed/'MIXEDOPEN.pdf';target.write_text('synthetic');os.utime(target,(1,1));(allowed/'MIXEDMTIME.pdf').write_text('synthetic')
   now=datetime.now(timezone.utc).isoformat()
   x=data/'recently-used.xbel';x.write_text(f'<xbel><bookmark href="{target.as_uri()}" visited="{now}"/></xbel>');x.chmod(0o600)
   def mod(action,payload):
    with socket.socket(socket.AF_UNIX) as so:
     so.settimeout(8);so.connect('/lab/base/run/ui.sock');so.sendall((json.dumps({'id':uuid.uuid4().hex,'method':'module_rpc','params':{'domain':'config_center','action':action,'payload':payload}})+'\n').encode());rep=json.loads(so.makefile('rb').readline());assert rep['ok'],rep;return rep['result']
   patch={'recent_file_history_enabled':True,'recent_file_history_roots':[str(allowed)],'recent_file_history_all_local':False}
   cfg=mod('get_domain',{'domain_key':'memory_config'})['data']
   mod('update_domain',{'domain_key':'memory_config','data':patch,'expected_memory_config':{k:cfg[k] for k in patch}})
   app.win.present(); state['resumed']=True
   return True
  if not app.win.get_mapped():return True
  i=state['i']
  if not state['sent']:
   if i in (1,3,4):
    old=app.session_id
    btn=next(w for w in subtree(app.win) if isinstance(w,Gtk.Button) and '新建对话' in (w.get_tooltip_text() or ''))
    btn.emit('clicked');assert app.session_id!=old and app.message_count==0
    assert 'QA_NATIVE_485' not in ' '.join(val(w) for w in subtree(app.chat_stream))
   q=['请记住，我叫QA_NATIVE_485','我叫什么名字？','忘记我的名字','我叫什么名字？','最近打开的 PDF'][i]
   app.input_buf.set_text(q);assert app._get_input_text()==q and app.input_view.get_mapped() and app.send_btn.get_mapped()
   app.send_btn.emit('clicked');state['sent']=True;return True
  body=' '.join(val(w) for w in subtree(app.chat_stream))
  expected=['已保存长期记忆','QA_NATIVE_485','已遗忘','本机还没有保存','MIXEDOPEN'][i]
  if expected not in body:
   state['last']=body[-800:];return True
  assert app.chat_stream.get_mapped() and app.chat_scroll.get_mapped()
  if i==3:
   assert 'QA_NATIVE_485' not in body
  if i==4:
   assert 'MIXEDMTIME' not in body
   print('PASS old launcher GUI recently opened PDF selected from synthetic XBEL, not newer-mtime unopened file',flush=True)
   state['done']=True;app.quit();return False
  state.update(i=i+1,sent=False,deadline=time.monotonic()+15);return True
 except Exception as e:
  state['error']=repr(e)
  if app:app.quit()
  return False
GLib.timeout_add(120,tick);sys.argv=[str(qt/'intentos-launcher.py'),'--show','--layout=launcher']
try:runpy.run_path(sys.argv[0],run_name='__main__')
except SystemExit:pass
assert state['done'],state
print('PASS actual visible GTK launcher: send explicit memory → click New conversation → retrieve → forget → New conversation → confirmed absent; no external provider configured.')
