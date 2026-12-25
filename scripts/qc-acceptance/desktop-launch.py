#!/usr/bin/python3
"""Q08 isolated display only. A mapped real GTK fixture acks its first frame.
Run with fixture-only HOME on a private D-Bus + headless Wayland compositor:
python3 desktop-launch.py /absolute/target/debug/intentosd /absolute/repo
Never run in a daily user session.
"""
import json, os, socket, subprocess, sys, time, uuid
from pathlib import Path

def await_(f,timeout=15):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if f(): return
        time.sleep(.05)
    raise RuntimeError("fixture timeout")

def main():
    home=Path.home()
    keyboard='--keyboard' in sys.argv[3:]
    nested = os.getenv("WAYLAND_DISPLAY","").startswith("qc-test-")
    xvfb = os.getenv("QC_ISOLATED_DESKTOP")=="1" and os.getenv("GDK_BACKEND")=="x11" and home.name.startswith("intentos-qc-ui-qa-")
    if not (home/'.qc-isolated-display').is_file() or not (nested or xvfb):
        raise SystemExit("Refusing non-isolated desktop")
    apps=home/'.local/share/applications';apps.mkdir(parents=True,exist_ok=True)
    prog=home/'fixture-gtk.py'
    prog.write_text("""import gi,sys
gi.require_version("Gtk","4.0")
from gi.repository import Gtk,GLib
from pathlib import Path
def activate(app):
 w=Gtk.ApplicationWindow(application=app,title="IntentOS controlled launch fixture")
 w.set_default_size(320,120); w.set_child(Gtk.Label(label="QC local fixture"))
 def frame(*args):
  with (Path.home()/'mapped.log').open('a') as f: f.write('frame\\n')
  GLib.timeout_add_seconds(1,lambda: (app.quit(),False)[-1])
  return False
 w.add_tick_callback(frame);w.present()
app=Gtk.Application(application_id="org.intentos.QcFixture")
app.connect("activate",activate);app.run([])
""")
    desktop=apps/'org.intentos.QcFixture.desktop'
    desktop.write_text('[Desktop Entry]\nType=Application\nName=QC fixture\nExec=/usr/bin/python3 '+str(prog)+'\nTerminal=false\n')
    failure=apps/'org.intentos.QcFailure.desktop'
    failure.write_text('[Desktop Entry]\nType=Application\nName=QC failing fixture\nExec=/usr/bin/false\nTerminal=false\n')
    display_context={"wayland":os.getenv("WAYLAND_DISPLAY"),"x11":os.getenv("DISPLAY")}
    daemon_env=dict(os.environ)
    daemon_env.pop("WAYLAND_DISPLAY",None);daemon_env.pop("DISPLAY",None)
    daemon=subprocess.Popen([sys.argv[1],"--no-web","--base-dir",str(home/'isolated-base'),"--repo-root",sys.argv[2]],env=daemon_env,stdout=subprocess.DEVNULL)
    try:
        await_(lambda: len(list((home/'isolated-base').glob('**/ui.sock'))) == 1)
        path=next((home/'isolated-base').glob('**/ui.sock'))
        def rpc(method,params):
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(7);sock.connect(str(path))
                sock.sendall((json.dumps(dict(id='q08-fixture',method=method,params=params))+'\n').encode())
                d=json.loads(sock.makefile('rb').readline());assert d["ok"], d.get('error','')
                return d["result"]
        view=rpc('quick_chat_catalog',{})
        assert any(a['desktop_id']==desktop.name for a in view['apps'])
        if keyboard:
            assert xvfb, "keyboard harness is X11-isolated only"
            env=dict(os.environ, INTENTOS_BASE_DIR=str(home/'isolated-base'))
            ui=subprocess.Popen(['/usr/bin/python3',str(Path(sys.argv[2])/'desktop/gtk-fallback/intentos-launcher.py'),'--show','--layout=launcher'],env=env,stdout=subprocess.DEVNULL)
            try:
                def window():
                    r=subprocess.run(['xdotool','search','--onlyvisible','--name','IntentOS.*随问'],capture_output=True,text=True)
                    return r.stdout.splitlines()[0] if r.returncode==0 else None
                await_(window); w=window()
                subprocess.run(['xdotool','windowfocus',w],check=True)
                time.sleep(.50)
                subprocess.run(['xdotool','type','QC fixture'],check=True)
                time.sleep(.30)
                assert not (home/'mapped.log').exists(), "typing must never launch"
                subprocess.run(['xdotool','key','Down','Return'],check=True)
                await_(lambda:(home/'mapped.log').exists())
                await_(lambda:not window())
                assert (home/'mapped.log').read_text()=='frame\n'
                print('Q07/Q08: real GTK typing → explicit keyboard selection → private Rust core → real GTK target first frame; launcher unmapped, no action on edit. Xvfb + isolated D-Bus, not physical shortcut.')
                return
            finally:
                ui.terminate();ui.wait(timeout=4)
        p=dict(epoch=view['epoch'],desktop_id=desktop.name,request_id=str(uuid.uuid4()),display_context=display_context)
        r=rpc('quick_chat_launch',p);assert r['status']=='requested_unverified', r
        # Sending the same logical request returns its old receipt, not a second launch.
        assert rpc('quick_chat_launch',p)['request_id']==p['request_id']
        def terminal_receipt(params):
            status=rpc('quick_chat_launch_status',{k:params[k] for k in ['epoch','request_id']})
            if status['terminal']:return status
            return None
        await_(lambda:terminal_receipt(p),10)
        status=terminal_receipt(p)
        assert status['status']=='unverifiable', status  # no configured StartupWMClass
        assert rpc('quick_chat_launch',p)==status
        fail_request=dict(p,desktop_id=failure.name,request_id=str(uuid.uuid4()))
        rpc('quick_chat_launch',fail_request)
        await_(lambda:terminal_receipt(fail_request),10)
        failure_status=terminal_receipt(fail_request)
        assert failure_status['status'] in ('failed','unverifiable','unknown'), failure_status
        assert rpc('quick_chat_launch',fail_request)==failure_status
        await_(lambda:(home/'mapped.log').exists());time.sleep(.25)
        assert (home/'mapped.log').read_text()=='frame\n'
        rpc('module_rpc',{'domain':'execution_hub','action':'set_security_mode','payload':{'mode':'strict'}})
        assert rpc('quick_chat_launch',dict(p,request_id=str(uuid.uuid4())))['status']=='denied'
        rpc('module_rpc',{'domain':'execution_hub','action':'set_security_mode','payload':{'mode':'balanced'}})
        desktop.unlink()
        assert rpc('quick_chat_launch',dict(p,request_id=str(uuid.uuid4())))['status']=='denied'
        print('Q08: exact indexed ID, policy → GIO accepted, independently observed GTK frame, bounded terminal receipt even for silent failing executable, repeated receipt no second launch, removed candidate refused. Isolated nested fixture, not L3.')
    finally:
        daemon.terminate();daemon.wait(timeout=4)
if __name__=="__main__":main()
