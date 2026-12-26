"""Exercise the installed GTK panel (not its mocked handlers) in a fresh HOME/daemon."""
import os,sys,time,runpy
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
 spin(lambda:state('pending'));button(card,'暂停').emit('clicked');spin(lambda:state('paused'))
 button(card,'恢复').emit('clicked');spin(lambda:state('pending'))
 button(card,'取消').emit('clicked');spin(modal);assert rows()[0]['status']=='pending'
 button(modal(),'确认').emit('clicked');spin(lambda:state('cancelled'))
 button(card,'删除').emit('clicked');spin(modal);button(modal(),'确认').emit('clicked');spin(lambda:state(None))
 print('PASS native GTK create (dismiss => no write), confirm => real DB readback, pause/resume, cancel confirm, delete confirm. No real bus or scheduled delivery.')
sys.exit(src['run_settings_ui'](smoke_ui=True,inspect_ui=test))
