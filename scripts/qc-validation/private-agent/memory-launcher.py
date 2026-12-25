import os,sys,time,runpy
from pathlib import Path
assert os.getenv('QC_ASSISTANT_REAL_FIXTURE')=='1' and Path.home()==Path('/lab/home')
import gi
gi.require_version('Gtk','4.0')
from gi.repository import Gtk,GLib
qt=Path('/source/desktop/gtk-fallback')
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
state={'i':0,'sent':False,'deadline':time.monotonic()+20,'done':False}
def tick():
 app=Gtk.Application.get_default()
 try:
  assert time.monotonic()<state['deadline'],('timeout',state['i'])
  if not app or not getattr(app,'win',None) or not app.win.get_mapped() or app.turn_busy:return True
  i=state['i']
  if not state['sent']:
   if i in (1,3):
    old=app.session_id
    btn=next(w for w in subtree(app.win) if isinstance(w,Gtk.Button) and '新建对话' in (w.get_tooltip_text() or ''))
    btn.emit('clicked');assert app.session_id!=old and app.message_count==0
    assert 'QA_NATIVE_485' not in ' '.join(val(w) for w in subtree(app.chat_stream))
   q=['请记住，我叫QA_NATIVE_485','我叫什么名字？','忘记我的名字','我叫什么名字？'][i]
   app.input_buf.set_text(q);assert app._get_input_text()==q and app.input_view.get_mapped() and app.send_btn.get_mapped()
   app.send_btn.emit('clicked');state['sent']=True;return True
  body=' '.join(val(w) for w in subtree(app.chat_stream))
  expected=['已保存长期记忆','QA_NATIVE_485','已遗忘','本机还没有保存'][i]
  if expected not in body:return True
  assert app.chat_stream.get_mapped() and app.chat_scroll.get_mapped()
  if i==3:
   assert 'QA_NATIVE_485' not in body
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
