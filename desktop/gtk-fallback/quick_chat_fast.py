"""A show-only warm path. No GTK imports or new daemon. No fallback after dispatch."""
import os

MODES = ("default","launcher","classic","immersive","capsule")


def pure_request(argv):
    if not argv or len(argv)>2:
        return None
    if argv[0] not in ("--show","--toggle"):
        return None
    mode=""
    if len(argv)==2:
        if not argv[1].startswith("--layout="):
            return None
        mode=argv[1][9:]
        if mode not in MODES:
            return None
    return ("toggle" if argv[0]=="--toggle" else "show")+":"+mode


def forward(argv):
    req=pure_request(argv)
    if req is None:
        return None
    try:
        from gi.repository import Gio, GLib
    except ImportError:
        return None
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return None
    try:
        bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
        def call(dest,path,iface,method,params):
            return bus.call_sync(dest,path,iface,method,params,None,Gio.DBusCallFlags.NO_AUTO_START,600,None)
        service="org.intentos.Launcher"
        name=call("org.freedesktop.DBus","/org/freedesktop/DBus","org.freedesktop.DBus","GetNameOwner",GLib.Variant("(s)",(service,))).unpack()[0]
        # Pin the unique owner; never activate a new service or replay to a replacement.
        path="/org/intentos/Launcher"
        desc=call(name,path,"org.gtk.Actions","Describe",GLib.Variant("(s)",("qc-display",))).unpack()
        if not desc or not desc[0][0] or desc[0][1]!="s":
            return None  # Old client. No display operation was sent.
    except GLib.Error:
        return None  # No activation has been attempted.
    payload={}
    for env,key in (("XDG_ACTIVATION_TOKEN","activation-token"),("DESKTOP_STARTUP_ID","desktop-startup-id")):
        v=os.environ.get(env)
        if v and len(v)<4096:
            payload[key]=GLib.Variant("s",v)
    try:
        call(name,path,"org.freedesktop.Application","ActivateAction",
             GLib.Variant("(sava{sv})",("qc-display",[GLib.Variant("s",req)],payload)))
        return 0
    except GLib.Error:
        return 75   # May already have toggled. Never retry or fall through.
