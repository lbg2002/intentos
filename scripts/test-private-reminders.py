#!/usr/bin/python3
"""Actual CLI + daemon + private fake DBus notification providers. No real desktop."""
from datetime import datetime,timedelta,timezone
import json,os,sqlite3,socket,subprocess,sys,time,uuid,tempfile
from pathlib import Path

def find_ready(fn, timeout=8):
    deadline=time.monotonic()+timeout
    while True:
        val=fn()
        if val:return val
        if time.monotonic()>deadline:raise AssertionError("fixture timeout")
        time.sleep(.08)

def server(base):
    import gi
    from gi.repository import Gio, GLib
    xml="""<node>
    <interface name="org.freedesktop.Notifications">
      <method name="Notify">
       <arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/>
       <arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/>
       <arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/>
      </method>
    </interface>
    <interface name="io.github.lbg2002.LiquidShell.Island">
      <method name="AgentActivity"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
    </interface></node>"""
    info=Gio.DBusNodeInfo.new_for_xml(xml)
    bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
    def receive(_conn,_sender,_path,_iface,method,params,inv):
        vals=params.unpack()
        if method=="Notify":
            note={"via":"desktop","summary":vals[3],"body":vals[4]}
            response=GLib.Variant("(u)",(1,))
        else:
            o=json.loads(vals[0]);note={"via":"island","payload":o["payload"],"op":o["op"]}
            response=GLib.Variant("(s)",(json.dumps({"ok":not (base/"reject-island").exists()}),))
        # Synthetic post-send acknowledgement contention. Release without
        # sending a command to the agent, so it must recover by itself.
        ack_lock = base/"hold-local-ack"
        if ack_lock.exists():
            ack_lock.unlink()
            con = sqlite3.connect("/tmp/base/data/state.db")
            con.execute("BEGIN IMMEDIATE")
            def release():
                con.rollback();con.close()
                return False
            GLib.timeout_add(1800, release)
        with (base/"receipts").open("a") as f:f.write(json.dumps(note,ensure_ascii=False)+"\n")
        inv.return_value(response)
    bus.register_object("/org/freedesktop/Notifications",info.interfaces[0],receive,None,None)
    bus.register_object("/io/github/lbg2002/LiquidShell/Island",info.interfaces[1],receive,None,None)
    for name in ["org.freedesktop.Notifications","io.github.lbg2002.LiquidShell"]:
        r=bus.call_sync("org.freedesktop.DBus","/org/freedesktop/DBus","org.freedesktop.DBus","RequestName",
            GLib.Variant("(su)",(name,4)),GLib.VariantType.new("(u)"),Gio.DBusCallFlags.NO_AUTO_START,2000,None)
        assert r.unpack()[0]==1,r
    (base/"ready").touch()
    GLib.MainLoop.new(None,False).run()

def run():
    os.umask(0o077)
    assert Path("/proc/1/comm").read_text().strip()=="bwrap"
    assert str(Path.home())=="/tmp/home" and os.environ.get("XDG_RUNTIME_DIR")=="/tmp/run"
    base=Path("/tmp/base");base.mkdir(mode=0o700)
    bus_state=Path("/tmp/busfixture");bus_state.mkdir()
    fake=subprocess.Popen(["/usr/bin/python3",__file__,"--server",str(bus_state)])
    daemon=None
    try:
        find_ready(lambda:(bus_state/"ready").exists())
        def start():
            p=subprocess.Popen(["/tmp/bin/intentosd","--base-dir",str(base),"--repo-root","/tmp/repo","--no-web"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            def ready():
                try:
                    out=subprocess.run(["/tmp/bin/intentosctl","--base-dir",str(base),"reminder","list"],capture_output=True,text=True,timeout=3)
                    return out.returncode==0 and json.loads(out.stdout)["scheduler_active"]
                except Exception:return False
            find_ready(ready);return p
        def stop(p):
            p.send_signal(2);p.wait(timeout=4)
        def cmd(*args,ok=True):
            p=subprocess.run(["/tmp/bin/intentosctl","--base-dir",str(base),"reminder",*args],capture_output=True,text=True,timeout=6)
            if ok:
                assert p.returncode==0,(args,p.stderr);return json.loads(p.stdout)
            assert p.returncode!=0,p.stdout
        def receipt():
            p=bus_state/"receipts"
            return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []
        def new(title,seconds=2,channel="desktop",repeat=None):
            id=str(uuid.uuid4())
            t=(datetime.now(timezone.utc)+timedelta(seconds=seconds)).isoformat(timespec="seconds")
            args=["create",title,"--at",t,"--channel",channel,"--id",id,"--confirm"]
            if repeat:args+=["--repeat-minutes",str(repeat)]
            return id,args
        def find(id):
            return next(o for o in cmd("list")["reminders"] if o["id"]==id)
        daemon=start()
        assert not cmd("list")["reminders"]
        def raw(action,payload):
            req={"id":"synthetic-boundary","method":"module_rpc","params":{"domain":"execution_hub","action":action,"payload":payload}}
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(5);client.connect(str(base/"run/ui.sock"))
                client.sendall((json.dumps(req)+"\n").encode())
                with client.makefile("rb") as f:return json.loads(f.readline())
        assert not raw("reminder_list",{"privacy_policy":"strict_isolated"})["ok"]
        assert not raw("reminder_list",{"privacy_policy":"ephemeral_read_only"})["ok"]
        assert not raw("reminder_list",{"privacy_policy":"unknown"})["ok"]
        assert not raw("reminder_create",{"confirmed":True,"command":"synthetic forbidden execution"})["ok"]
        # No schema writes on mere list when user never enabled reminders.
        db=base/"data/state.db"
        with sqlite3.connect("file:"+str(db)+"?mode=ro",uri=True) as c:
            assert not c.execute("SELECT 1 FROM sqlite_master WHERE name='local_reminders_v1'").fetchone()
        cmd("create","synthetic no confirmation","--at","2099-01-01T00:00:00+00:00",ok=False)
        id,args=new("SYNTH_PRIVATE_REMINDER_A",3)
        out=cmd(*args);assert out["reminder"]["id"]==id
        assert cmd(*args)["reminder"]["id"]==id # idempotency
        cmd("pause",id,"--confirm");time.sleep(3.2)
        assert not receipt() and find(id)["status"]=="paused"
        cmd("resume",id,"--confirm")
        find_ready(lambda:find(id)["status"]=="completed")
        assert find(id)["last_result"]=="accepted"
        assert len(receipt())==1 and receipt()[0]["body"]==""
        assert "SYNTH_PRIVATE" not in json.dumps(receipt())
        cmd("ack",id,"--confirm");assert not find(id)["unread"]
        stop(daemon);daemon=start();time.sleep(.25);assert len(receipt())==1
        iid,ia=new("SYNTH_PRIVATE_REMINDER_B",2,"island",1)
        cmd(*ia);find_ready(lambda:find(iid)["last_result"]=="accepted")
        row=find(iid);assert row["status"]=="pending" and row["repeat_minutes"]==1 and row["unread"]
        assert len(receipt())==2 and receipt()[-1]["via"]=="island" and "SYNTH_PRIVATE" not in json.dumps(receipt())
        cmd("cancel",iid,"--confirm");cmd("delete",iid,"--confirm")
        # Simulate a crash after claim but before ack using synthetic private DB only.
        cid,ca=new("SYNTH_PRIVATE_CRASH",120)
        cmd(*ca);stop(daemon);daemon=None
        with sqlite3.connect(db) as c:c.execute("UPDATE local_reminders_v1 SET status='delivering',last_result='attempting',occurrence=due WHERE id=?",(cid,))
        daemon=start();row=find(cid);assert row["status"]=="completed" and row["last_result"]=="unknown" and row["unread"]
        assert len(receipt())==2
        (bus_state/"reject-island").touch()
        rid,ra=new("SYNTH_PRIVATE_REJECT",2,"island");cmd(*ra)
        find_ready(lambda:find(rid)["status"]=="completed")
        assert find(rid)["last_result"]=="unavailable" and len(receipt())==3
        stop(daemon);daemon=start();time.sleep(.25);assert len(receipt())==3
        # Hold a SQLite writer across the deadline and past busy_timeout; a
        # scheduler asleep awaiting the next user action would never deliver.
        bid,ba=new("SYNTH_PRIVATE_BUSY",2);cmd(*ba)
        with sqlite3.connect(db) as locked:
            locked.execute("BEGIN IMMEDIATE")
            time.sleep(3.5)
            assert len(receipt())==3
        # Read only the fixture bus log; no RPC/list/mutation to wake the daemon.
        find_ready(lambda:len(receipt())==4)
        assert find(bid)["last_result"]=="accepted"

        # Lose the local write opportunity after the bus has accepted. Only
        # the guarded SQLite acknowledgement may retry, not the notification.
        (bus_state/"hold-local-ack").touch()
        aid,aa=new("SYNTH_PRIVATE_POST_SEND_BUSY",2);cmd(*aa)
        find_ready(lambda:len(receipt())==5)
        def accepted_locally():
            with sqlite3.connect("file:"+str(db)+"?mode=ro",uri=True) as con:
                return con.execute("SELECT status,last_result FROM local_reminders_v1 WHERE id=?",(aid,)).fetchone()==("completed","accepted")
        find_ready(accepted_locally)
        assert len(receipt())==5
        stop(daemon);daemon=start();time.sleep(.25);assert len(receipt())==5
        print("PASS: actual daemon+CLI, pause/resume, idempotent create/list, private desktop/Island methods with generic text, repeat/cancel/ack/delete, crash recovery, autonomous retry after SQLite contention before/after delivery and no re-delivery.")
    finally:
        if daemon is not None and daemon.poll() is None:daemon.terminate();daemon.wait(timeout=5)
        fake.terminate();fake.wait(timeout=5)

if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--server":server(Path(sys.argv[2]))
    elif len(sys.argv)>1 and sys.argv[1]=="--inside":run()
    else:
        # Caller passes binaries from the actual build. Entire user's home is masked.
        target=Path(sys.argv[1]).resolve()
        root=Path(__file__).resolve().parents[1]
        # A completely separate synthetic test bus; its own configuration
        # avoids querying unavailable host AppArmor policy from the PID mount.
        # Never change the host's bus or security profile.
        config="""<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen><auth>EXTERNAL</auth>
        <apparmor mode="disabled"/><policy context="default"><allow send_destination="*"/>
        <allow receive_sender="*"/><allow own="*"/></policy></busconfig>"""
        with tempfile.NamedTemporaryFile(mode="w",prefix="intentos-test-bus-",suffix=".conf") as f:
            f.write(config);f.flush()
            subprocess.run(["bwrap","--unshare-user","--unshare-pid","--unshare-net","--unshare-ipc","--new-session","--die-with-parent","--ro-bind","/","/","--tmpfs",str(Path.home()),"--tmpfs","/run/user","--proc","/proc","--dev","/dev","--tmpfs","/tmp",
                "--ro-bind",str(root),"/tmp/repo","--ro-bind",f.name,"/tmp/test-bus.conf",
                "--ro-bind",str(target/"intentosd"),"/tmp/bin/intentosd","--ro-bind",str(target/"intentosctl"),"/tmp/bin/intentosctl",
                "--dir","/tmp/home","--dir","/tmp/run","--clearenv","--setenv","PATH","/usr/bin:/bin","--setenv","HOME","/tmp/home","--setenv","XDG_RUNTIME_DIR","/tmp/run",
                "--setenv","XDG_CONFIG_HOME","/tmp/config","--setenv","XDG_DATA_HOME","/tmp/data","--setenv","XDG_STATE_HOME","/tmp/state","--setenv","XDG_CACHE_HOME","/tmp/cache","--chdir","/tmp",
                "--","dbus-run-session","--config-file=/tmp/test-bus.conf","--","/usr/bin/python3","/tmp/repo/scripts/test-private-reminders.py","--inside"],check=True,timeout=60)
