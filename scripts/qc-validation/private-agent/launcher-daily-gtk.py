"""Run only in an isolated core-gtk fixture; no real account, document or clipboard."""
import os, sys, time, runpy
from pathlib import Path
assert os.getenv('QC_ASSISTANT_REAL_FIXTURE')=='1' and Path.home()==Path('/lab/home')
import gi
gi.require_version('Gtk','4.0')
from gi.repository import Gtk,GLib,Gdk
qt=Path('/source/desktop/gtk-fallback')
sys.path.insert(0,str(qt))
phase=0
finished=False
failure=[]
start=time.monotonic()
def tick():
    global phase, finished
    a=Gtk.Application.get_default()
    try:
        assert time.monotonic()-start < 25, ("timeout",phase)
        if not a or not getattr(a,'win',None) or not a.win.get_mapped():return True
        surface=a.quick_surface
        if phase==0:
            a.input_buf.set_text('/')
            phase+=1;return True
        if phase==1:
            if len(surface.template_choices)<2:return True
            assert surface.candidates.get_mapped()
            want=surface.template_choices[1][0]['prompt']
            for k in [Gdk.KEY_Down,Gdk.KEY_Down,Gdk.KEY_Return]:
                assert a.on_input_key_pressed(None,k,0,0)
            assert a._get_input_text()==want and a.message_count==0 and not a.turn_busy
            a.input_buf.set_text('看 @')
            path=r'/synthetic/docs/C:\name\1.pdf'
            a._complete_at_mention(path)
            assert a._get_input_text()=='看 @'+path+' '
            old=(a.session_id,a.incognito,a.activation_epoch)
            a._qc_insert_file_reference(old,path)
            reference=a._get_input_text();assert reference.endswith('参考文件路径：'+path)
            a._hide_window();a.win.present()
            a._qc_insert_file_reference(old,'/synthetic/stale.pdf')
            a._qc_insert_file_reference((a.session_id,a.incognito,a.activation_epoch),'bad\nname')
            assert a._get_input_text()==reference and a.message_count==0
            phase+=1;return True
        if phase==2:
            if a._quit_blocked():return True
            assert a.on_window_key_pressed(None,Gdk.KEY_q,0,Gdk.ModifierType.CONTROL_MASK)
            d=a.quit_dialog
            assert d.get_widget_for_response(Gtk.ResponseType.ACCEPT).get_label()=='放弃草稿并退出'
            assert d.get_default_widget() is d.get_widget_for_response(Gtk.ResponseType.CANCEL)
            d.response(Gtk.ResponseType.CANCEL)
            assert a.quit_dialog is None and a._get_input_text()
            a._confirm_quit();a.input_buf.set_text('new unsent')
            a.quit_dialog.response(Gtk.ResponseType.ACCEPT)
            assert a._get_input_text()=='new unsent'
            a.turn_busy=True;a._confirm_quit()
            assert a.quit_dialog.get_widget_for_response(Gtk.ResponseType.ACCEPT) is None
            a.quit_dialog.response(Gtk.ResponseType.CANCEL);a.turn_busy=False
            a._confirm_quit();a._hide_window()
            assert a.quit_dialog is None
            a.win.present()
            phase+=1;return True
        if phase==3:
            if a._quit_blocked():return True
            assert a._get_input_text()=='new unsent'
            a._confirm_quit();a.quit_dialog.response(Gtk.ResponseType.ACCEPT)
            finished=True;return False
    except BaseException as exc:
        failure.append(repr(exc))
        if a:a.quit()
        return False
GLib.timeout_add(80,tick)
sys.argv=[str(qt/'intentos-launcher.py'),'--show','--layout=launcher']
try:runpy.run_path(sys.argv[0],run_name='__main__')
except SystemExit:pass
assert finished and not failure,(phase,failure)
print('PASS visible GTK: inline keyboard templates without submit; literal and stale file references; hide preserves draft; Ctrl+Q cancel default, active turn lockout, stale approval rejection and explicit quit.')
