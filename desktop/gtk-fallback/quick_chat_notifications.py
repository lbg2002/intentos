"""Background state hints only: no prompt, reply, error, title, URI or approval action."""
from collections import OrderedDict
from uuid import uuid4

class TurnNotifications:
    STATES = {"approval": "随问有一项操作待确认", "completed": "随问任务已完成", "failed": "随问任务未完成",
              "launch_verified":"随问已确认应用窗口", "launch_unverified":"随问未能确认应用窗口", "launch_failed":"随问未能启动应用"}

    def __init__(self, application, deliver=None):
        self.application = application
        self.enabled = False
        self._turns = OrderedDict()
        self._deliver = deliver

    def event(self, turn_id, state, *, hidden, private, foreground_error=False):
        error_hint = foreground_error is True and state in ("failed","launch_unverified","launch_failed","launch_verified")
        if (not error_hint and self.enabled is not True) or state not in self.STATES or private is not False:
            return False
        if not isinstance(turn_id, str) or not 1 <= len(turn_id) <= 192:
            return False
        key, seen, terminal = self._turns.pop(turn_id, (None, set(), False))
        key = key or str(uuid4())
        self._turns[turn_id] = key, seen, terminal
        while len(self._turns) > 256:
            self._turns.popitem(last=False)
        if terminal or state in seen:
            return False
        seen.add(state)
        self._turns[turn_id] = key, seen, state != "approval"
        if hidden is not True and not error_hint:
            return False
        try:
            if self._deliver is None:
                from gi.repository import Gio, GLib
                conn=self.application.get_dbus_connection()
                if conn is None:
                    return False
                # Do not autostart a helper or leave silence if no desktop
                # notification service owns a standard name. Only this small,
                # local session-bus check (80ms bound) runs for a terminal hint.
                reply=conn.call_sync("org.freedesktop.DBus","/org/freedesktop/DBus","org.freedesktop.DBus",
                    "ListNames",None,GLib.VariantType.new("(as)"),Gio.DBusCallFlags.NO_AUTO_START,80,None)
                names=reply.unpack()[0]
                if not any(x in names for x in ("org.freedesktop.Notifications","org.gtk.Notifications")):
                    return False
                self.application.send_notification("quick-chat-"+key, Gio.Notification.new(self.STATES[state]))
            else:
                self._deliver("quick-chat-"+key, self.STATES[state])
            return True
        except Exception:
            # Missing desktop/optional extension: no helper process, retries or focus grabs.
            return False
