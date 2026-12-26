"""Explicit, reversible per-user GNOME keyboard shortcut (never at app startup)."""
import argparse
import sys
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk

BASE = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM = BASE + ".custom-keybinding"
PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/intentos-quick-chat/"
COMMAND = "intentos-launcher --toggle"
NAME = "IntentOS · 随问"


def canonical(text):
    try:
        valid, key, mods = Gtk.accelerator_parse(text)
        return Gtk.accelerator_name(key, mods) if valid and mods and Gtk.accelerator_valid(key, mods) else None
    except (TypeError, ValueError):
        return None


def run(action, accelerator):
    source = Gio.SettingsSchemaSource.get_default()
    main = Gio.Settings.new(BASE)
    paths = list(main.get_strv("custom-keybindings"))
    owned = Gio.Settings.new_with_path(CUSTOM, PATH)
    existing = [owned.get_string(k) for k in ("command", "name", "binding")]
    if any(existing) and existing[:2] != [COMMAND, NAME]:
        raise ValueError("专用路径已被其他设置使用，没有修改")
    if action == "disable":
        if PATH not in paths:
            return "未注册"
        if not main.set_strv("custom-keybindings", [p for p in paths if p != PATH]):
            raise ValueError("快捷键路径不可写")
        if PATH in main.get_strv("custom-keybindings"):
            raise ValueError("移除未确认")
        for k in ("command", "name", "binding"):
            owned.reset(k)
        Gio.Settings.sync()
        return "已移除随问绑定，其他快捷键不变"
    target = canonical(accelerator)
    if not target:
        raise ValueError("需要含修饰键的有效快捷键")
    for path in paths:
        if path != PATH and canonical(Gio.Settings.new_with_path(CUSTOM, path).get_string("binding")) == target:
            raise ValueError("与其他自定义快捷键冲突")
    for domain in (BASE, "org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings", "org.gnome.mutter.keybindings", "org.gnome.mutter.wayland.keybindings"):
        schema = source.lookup(domain, True)
        if not schema:
            continue
        prefs = Gio.Settings.new(domain)
        for key in schema.list_keys():
            value = prefs.get_value(key)
            if value.get_type_string() == "as" and key != "custom-keybindings" and any(canonical(x) == target for x in value.unpack()):
                raise ValueError("已被系统快捷键占用：" + key)
    shell = Gio.Settings.new("org.gnome.shell")
    if (not shell.get_boolean("disable-user-extensions") and
            any(("quick-chat" in x or "intentos" in x) for x in shell.get_strv("enabled-extensions"))):
        raise ValueError("传统扩展可能已登记快捷键；请先从其设置解除绑定或停用扩展")
    if action == "check":
        return "未发现已知冲突；仍需实际按键验证"
    if not all(owned.is_writable(k) for k in ("command", "name", "binding")) or not main.is_writable("custom-keybindings"):
        raise ValueError("系统快捷键不可写")
    owned.delay()
    if not all(owned.set_string(k, v) for k, v in (("command", COMMAND), ("name", NAME), ("binding", target))):
        owned.revert()
        raise ValueError("写入失败，已回退")
    owned.apply()
    if PATH not in paths and not main.set_strv("custom-keybindings", [*paths, PATH]):
        for k, v in zip(("command", "name", "binding"), existing):
            owned.set_string(k, v)
        owned.apply()
        raise ValueError("无法登记快捷键")
    Gio.Settings.sync()
    if PATH not in main.get_strv("custom-keybindings") or owned.get_string("binding") != target:
        raise ValueError("读回与写入不符，请检查绑定")
    return "已登记并读回；请实际按键验证"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("check", "enable", "disable"))
    p.add_argument("accelerator", nargs="?", default="<Super><Shift>space")
    args = p.parse_args()
    try:
        print(run(args.action, args.accelerator))
    except (ValueError, RuntimeError) as e:
        sys.exit(str(e))
