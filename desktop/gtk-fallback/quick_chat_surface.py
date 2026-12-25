"""Optional independent GTK surface, composed around the existing turn editor and chat log."""
from pathlib import Path
import re
import time
import uuid
import threading
import gi
from gi.repository import Gdk, Gio, GLib, Gtk, Pango
from quick_chat_search import Catalog, arithmetic, norm, strip_open
from quick_chat_prompts import defaults as prompt_defaults, matches as match_prompts

try:
    gi.require_version("GioUnix", "2.0")
    from gi.repository import GioUnix
except (ValueError, ImportError):
    GioUnix = None


# Settings reads literal declarations without importing GTK or activating a window.
# Opt-in client support, NOT an L3/L4 certification or a new installation default.
QUICK_CHAT_LAYOUT_CONTRACT = 1
QUICK_CHAT_PERSISTABLE_LAYOUTS = ("launcher", "classic", "immersive", "capsule")

_LAYOUT_LABELS = (
    ("launcher", "悬浮输入条", "view-paged-symbolic"),
    ("classic", "经典浮窗", "window-restore-symbolic"),
    ("immersive", "沉浸全屏", "view-fullscreen-symbolic"),
    ("capsule", "紧凑胶囊", "pan-down-symbolic"),
)


def display_context(display):
    """Only the actual GTK display, with a local display identifier.
    Never transport credentials, D-Bus addresses, arbitrary paths or tokens.
    """
    if display is None:
        return None
    try:
        typ=display.__gtype__.name
        name=display.get_name()
    except (AttributeError,TypeError):
        return None
    if typ=="GdkWaylandDisplay" and isinstance(name,str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}",name):
        return {"wayland":name,"x11":None}
    if typ=="GdkX11Display" and isinstance(name,str) and re.fullmatch(r":[0-9]{1,5}(?:\.[0-9]{1,2})?",name):
        return {"wayland":None,"x11":name}
    return None


class QuickSurface:
    def __init__(self, app, rpc, settings, card, header, bar):
        self.a, self.rpc, self.open_settings = app, rpc, settings
        self.card, self.header = card, header
        self.catalog = None
        self.loaded = 0.0
        self.loading = False
        self.retry_catalog_after = 0.0
        self.generation = 0
        self.selection = -1
        self.template_choices = []
        self.listed = []
        self.flight = None
        self.verification = None
        self.verify_source = 0
        self.notice_source = 0
        self.verify_deadline = 0.0
        self.launch_generation = 0
        self.render_source = 0
        self.last_shape = None
        self.classic_size = (480, 640)
        self.launcher_width = 692
        self.full_mode = "launcher"
        self.return_to = None
        self.capsule_return = False
        self.auto_hide = False
        self.settings_open = False
        self.pending_layout = None
        self.pref_ticket = 0
        self.pref_time = 0.0
        self.pref_busy = False
        self.pref_data = {}
        self.restore_default = False
        self.external_settings = settings
        self.focused = False
        self.anchor_tick = 0
        self.switch_token = 0
        self.selection_tick = 0
        self.user_gesture = 0
        self.collapsed_reply = False
        self.prompt_rows=[]
        self.prompt_identity=None
        self.prompt_loading=False
        self._icon_cache = {}
        self._icon_cache_epoch = None
        self._layout_checks = {}

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.note_gesture)
        app.win.add_controller(keys)
        click = Gtk.GestureClick()
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self.note_gesture)
        app.win.add_controller(click)

        # Quiet reading top strip (shown only in compact modes while conversation is open).
        self.reading_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.reading_bar.add_css_class("qc-reading-bar")
        self.compact_model_btn = Gtk.Button(label="自动 · 默认 ▾")
        self.compact_model_btn.add_css_class("qc-bar-pill")
        self.compact_model_btn.set_tooltip_text("切换模型与后端引擎")
        self.compact_model_btn.connect("clicked", self._toggle_model_switcher)
        self.reading_bar.append(self.compact_model_btn)

        self.compact_incog_lbl = Gtk.Label(label="无痕")
        self.compact_incog_lbl.add_css_class("qc-incog-badge")
        self.compact_incog_lbl.set_visible(False)
        self.reading_bar.append(self.compact_incog_lbl)

        r_spacer = Gtk.Box(hexpand=True)
        self.reading_bar.append(r_spacer)

        self.collapse_btn = self._make_bar_icon(
            "go-down-symbolic", "收起对话，保留会话", self.collapse_to_pill
        )
        self.history_btn = self._make_bar_icon(
            "document-open-recent-symbolic", "最近会话 (Ctrl+H)", self._open_recent
        )
        self.new_compact_btn = self._make_bar_icon(
            "list-add-symbolic", "新建会话 (Ctrl+N)", lambda: self.a.start_new_session()
        )
        self.immersive_btn = self._make_bar_icon(
            "view-fullscreen-symbolic", "进入沉浸阅读 (Esc 返回)", self._toggle_immersive
        )
        self.hide_btn = self._make_bar_icon(
            "window-close-symbolic", "隐藏随问 (Esc)", lambda: self.a._hide_window()
        )
        for btn in (
            self.collapse_btn,
            self.history_btn,
            self.new_compact_btn,
            self.immersive_btn,
            self.hide_btn,
        ):
            self.reading_bar.append(btn)
        self.reading_bar.set_visible(False)
        card.insert_child_after(self.reading_bar, header)

        # Left static brand ring (opens Quick Settings deep-link).
        self.ring = Gtk.Button()
        img = Gtk.Image.new_from_file(str(Path(__file__).with_name("quick-chat-ring.svg")))
        img.set_pixel_size(24)
        self.ring.set_child(img)
        self.ring.set_tooltip_text("随问设置 (Ctrl+,)")
        self.ring.update_property([Gtk.AccessibleProperty.LABEL], ["随问设置"])
        self.ring.connect("clicked", lambda *_: self.show_settings())
        self.ring.add_css_class("qc-icon")
        self.ring.set_valign(Gtk.Align.CENTER)
        bar.prepend(self.ring)

        # Small restore chip shown inside composer when user collapses a live reply back to pill.
        self.restore_btn = Gtk.Button(label="继续对话")
        self.restore_btn.add_css_class("qc-restore-pill")
        self.restore_btn.set_valign(Gtk.Align.CENTER)
        self.restore_btn.set_tooltip_text("恢复当前会话内容")
        self.restore_btn.connect("clicked", lambda *_: self.restore_from_pill())
        self.restore_btn.set_visible(False)
        bar.append(self.restore_btn)

        # Right '+' popover button (swaps cleanly with 38x38 circular send/stop).
        self.more = Gtk.MenuButton(icon_name="list-add-symbolic")
        self.more.add_css_class("qc-icon")
        self.more.set_valign(Gtk.Align.CENTER)
        self.more.set_tooltip_text("更多操作")
        self.more.update_property([Gtk.AccessibleProperty.LABEL], ["更多操作"])
        self.pop = Gtk.Popover()
        self.pop.add_css_class("qc-popover")
        self.pop.set_has_arrow(False)
        self.menubox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.menubox.set_size_request(214, -1)
        self._build_more_menu(app)
        self.pop.set_child(self.menubox)
        self.more.set_popover(self.pop)
        bar.append(self.more)

        self.candidates = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.candidates.add_css_class("qc-choices")
        card.append(self.candidates)
        self.notice = Gtk.Button()
        self.notice.add_css_class("qc-notice-banner")
        self.notice.connect("clicked", self.verify)
        card.append(self.notice)

        self.ring.set_visible(False)
        self.more.set_visible(False)
        self.candidates.set_visible(False)
        self.notice.set_visible(False)

        # Existing controls and the same GtkTextBuffer remain alive on every switch.
        app.win.connect("notify::is-active", self.on_active)
        self.leaving_fullscreen = False
        app.win.connect("notify::fullscreened", self.fullscreen_changed)
        app.win.connect("unmap", lambda *_: self.drop_anchor())
        self.children = app.chat_stream.observe_children()
        self.children.connect("items-changed", lambda *_: self.sync_shape())

    def _make_bar_icon(self, icon_name, tooltip, callback):
        btn = Gtk.Button(icon_name=icon_name)
        btn.add_css_class("qc-bar-icon")
        btn.set_tooltip_text(tooltip)
        btn.update_property([Gtk.AccessibleProperty.LABEL], [tooltip])
        btn.connect("clicked", lambda *_: callback())
        return btn

    def _add_menu_heading(self, text):
        lbl = Gtk.Label(label=text, xalign=0)
        lbl.add_css_class("qc-menu-heading")
        self.menubox.append(lbl)

    def _add_menu_sep(self):
        sep = Gtk.Box()
        sep.add_css_class("qc-menu-sep")
        self.menubox.append(sep)

    def _add_menu_item(self, label, icon_name, callback, shortcut="", trailing_widget=None):
        btn = Gtk.Button()
        btn.add_css_class("qc-menu-item")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
        img = Gtk.Image.new_from_icon_name(icon_name)
        img.set_pixel_size(15)
        row.append(img)
        lbl = Gtk.Label(label=label, xalign=0, hexpand=True)
        row.append(lbl)
        if shortcut:
            sc = Gtk.Label(label=shortcut, xalign=1)
            sc.add_css_class("qc-menu-shortcut")
            row.append(sc)
        if trailing_widget is not None:
            row.append(trailing_widget)
        btn.set_child(row)

        def chosen(_btn, cb=callback):
            self.pop.popdown()
            cb()

        btn.connect("clicked", chosen)
        self.menubox.append(btn)
        return btn

    def _build_more_menu(self, app):
        self._add_menu_heading("会话")
        self._add_menu_item("新建会话", "list-add-symbolic", app.start_new_session, "Ctrl+N")
        self._add_menu_item("最近会话", "document-open-recent-symbolic", self._open_recent, "Ctrl+H")

        self._add_menu_sep()
        self._add_menu_heading("上下文")
        self._add_menu_item("附加剪贴板", "edit-paste-symbolic", app._capture_clipboard_context)
        if getattr(app, "_qc_choose_hint_file", None):
            self._add_menu_item("选择文件引用", "document-open-symbolic", app._qc_choose_hint_file)
        if getattr(app, "_qc_insert_template", None):
            self._add_menu_item("快捷提示", "starred-symbolic", app._qc_insert_template, "Ctrl+Shift+P")
        self._add_menu_item("语音输入", "audio-input-microphone-symbolic", lambda: app.on_mic_clicked(None))

        self._add_menu_sep()
        self._add_menu_heading("显示方式")
        self.back_to_capsule = self._add_menu_item(
            "返回胶囊", "pan-down-symbolic", lambda: self.apply("capsule")
        )
        self.back_to_capsule.set_visible(False)
        for key, label, icon_name in _LAYOUT_LABELS:
            chk = Gtk.Image.new_from_icon_name("object-select-symbolic")
            chk.set_pixel_size(14)
            chk.set_visible(key == app.layout)
            self._layout_checks[key] = chk
            self._add_menu_item(label, icon_name, lambda k=key: self.apply(k), trailing_widget=chk)

        self._add_menu_sep()
        self._add_menu_item("随问设置", "emblem-system-symbolic", self.show_settings, "Ctrl+,")
        if hasattr(app, "_confirm_quit"):
            self._add_menu_item("退出随问", "application-exit-symbolic", app._confirm_quit, "Ctrl+Q")

    def set_compact_model_label(self, text):
        if hasattr(self, "compact_model_btn") and self.compact_model_btn is not None:
            self.compact_model_btn.set_label(text)

    def _toggle_model_switcher(self):
        if hasattr(self.a, "model_pill_btn"):
            self.a.model_pill_btn.set_active(not self.a.model_pill_btn.get_active())

    def _open_recent(self):
        opener = getattr(self.a, "_open_recent_sessions_popover", None)
        if callable(opener):
            anchor = self.history_btn if self.reading_bar.get_visible() else self.more
            opener(anchor)

    def _toggle_immersive(self):
        if self.a.layout == "immersive":
            target = self.return_to or self.full_mode or "launcher"
            self.return_to = None
            self.apply(target)
        else:
            self.apply("immersive")

    def collapse_to_pill(self):
        if not self.compact:
            return
        self.collapsed_reply = True
        self.sync_shape()
        if hasattr(self.a, "input_view"):
            self.a.input_view.grab_focus()

    def restore_from_pill(self):
        self.collapsed_reply = False
        self.sync_shape()
        if hasattr(self.a, "input_view"):
            self.a.input_view.grab_focus()

    @property
    def compact(self):
        return self.a.layout != "classic"

    def show_settings(self):
        self.settings_open = True
        try:
            self.external_settings("interaction")
        except OSError:
            self.settings_open = False

    def on_active(self, win, _spec):
        if win.is_active():
            self.focused = True
            self.settings_open = False
            return
        if (
            self.focused
            and self.auto_hide
            and self.compact
            and win.get_visible()
            and not self.a.composing
            and not self.settings_open
            and not self.pop.get_visible()
            and not getattr(self.a, "_active_path_chooser", None)
            and not any(w is not win and w.get_visible() and w.get_transient_for() is win
                        for w in Gtk.Window.list_toplevels())
        ):
            self.a._hide_window()
        self.focused = False

    def prefs(self, req_layout, module_rpc):
        self.pref_ticket += 1
        # An already-open draft/turn keeps its chosen presentation on a hot
        # toggle. Only first launch or an explicit settings "default" reloads it.
        self.restore_default = req_layout == "default" or (req_layout is None and self.pref_ticket == 1)
        if not self.restore_default:
            self.apply(req_layout)
        if not self.pref_busy and (req_layout == "default" or time.monotonic() - self.pref_time > 2):
            self.pref_busy = True

            def worker():
                try:
                    response = module_rpc("config_center", "get_domain", {"domain_key": "interaction_config"}, timeout=2)
                    data = response["result"]["data"] if response.get("ok") else None
                except Exception:
                    data = None

                def finish():
                    self.pref_busy = False
                    if isinstance(data, dict):
                        self.pref_data = data
                        self.pref_time = time.monotonic()
                    if self.a.win.get_visible():
                        self.apply_prefs()
                    return False

                GLib.idle_add(finish)

            threading.Thread(target=worker, daemon=True).start()
        elif not self.pref_busy:
            self.apply_prefs()

    def apply_prefs(self):
        cfg = self.pref_data
        self.auto_hide = cfg.get("auto_hide_on_focus_loss") is True
        if cfg.get("quick_chat_blur") == "off":
            self.card.add_css_class("qc-opaque")
        else:
            self.card.remove_css_class("qc-opaque")
        notifier = getattr(self.a, "quick_notifications", None)
        if notifier:
            notifier.enabled = cfg.get("quick_chat_notifications") is True
        # Never change global GTK animation settings, other applications, or the desktop.
        gtk_settings = Gtk.Settings.get_default()
        anim_on = bool(gtk_settings.get_property("gtk-enable-animations")) if gtk_settings else True
        reduced = cfg.get("quick_chat_motion") == "reduced" or not anim_on
        if reduced:
            self.a.win.add_css_class("qc-reduced-motion")
        else:
            self.a.win.remove_css_class("qc-reduced-motion")
        for rev in (self.a.memory_revealer, self.a.security_revealer, self.a.switcher_revealer):
            rev.set_transition_duration(0 if reduced else 150)
        if cfg.get("theme") in ("light", "dark"):
            self.a._apply_theme(cfg["theme"] == "light")
        elif cfg.get("theme") == "system" and hasattr(self.a, "_sync_system_theme"):
            self.a._sync_system_theme()
        raw_w = cfg.get("quick_chat_width")
        try:
            new_w = 692 if raw_w is None or isinstance(raw_w, bool) else max(520, min(900, int(raw_w)))
        except (TypeError, ValueError):
            new_w = 692
        width_changed = new_w != self.launcher_width
        self.launcher_width = new_w
        if hasattr(self.a, "_apply_appearance_css"):
            self.a._apply_appearance_css(cfg)
        if self.restore_default:
            mode = cfg.get("quick_chat_layout")
            self.apply(mode if mode in ("classic", "launcher", "capsule", "immersive") else "classic")
        elif width_changed and self.compact:
            self.last_shape = None
            self.sync_shape()

    def note_gesture(self, *_):
        self.user_gesture += 1
        return False

    def drop_anchor(self):
        if self.selection_tick:
            self.a.win.remove_tick_callback(self.selection_tick)
            self.selection_tick = 0
        if self.anchor_tick:
            self.a.win.remove_tick_callback(self.anchor_tick)
            self.anchor_tick = 0

    def remember_anchor(self):
        self.drop_anchor()
        adj = self.a.chat_scroll.get_vadjustment()
        if (
            not self.a.win.get_mapped()
            or not self.a.chat_scroll.get_visible()
            or adj.get_value() < 1
            or adj.get_upper() - adj.get_page_size() - adj.get_value() < 36
        ):
            return None
        y = adj.get_value()
        row = self.a.chat_stream.get_first_child()
        while row is not None:
            r = row.get_allocation()
            if r.y + r.height > y:
                return row, (y - r.y) / max(1, r.height)
            row = row.get_next_sibling()
        return None

    def repair_anchor(self, anchor):
        if not anchor or not self.a.win.get_mapped():
            return
        row, fraction = anchor
        # One post-layout pass; no permanent frames or allocation->resize feedback.
        frames = 0

        def tick(*_):
            nonlocal frames
            frames += 1
            if frames < 2:
                return True
            self.anchor_tick = 0
            if row.get_parent() is self.a.chat_stream:
                r = row.get_allocation()
                self.a.chat_scroll.get_vadjustment().set_value(r.y + fraction * r.height)
            return False

        self.anchor_tick = self.a.win.add_tick_callback(tick)

    def apply(self, layout, transient=False):
        if layout not in ("launcher", "classic", "immersive", "capsule"):
            return False
        if self.a.composing:
            self.pending_layout = layout
            return False
        self.pending_layout = None
        prev = self.a.layout
        if prev == layout and self.last_shape is not None:
            return True
        anchor = self.remember_anchor()
        self.switch_token += 1
        tok = self.switch_token
        buf = self.a.input_buf
        selected = buf.get_selection_bounds()
        if selected:
            selection = (
                buf.get_iter_at_mark(buf.get_insert()).get_offset(),
                buf.get_iter_at_mark(buf.get_selection_bound()).get_offset(),
            )
        else:
            selection = None
        if prev == "classic" and self.a.win.get_mapped() and self.a.win.get_width() > 0 and self.a.win.get_height() > 0:
            self.classic_size = (max(360, self.a.win.get_width()), max(280, self.a.win.get_height()))
        if prev == "immersive" and layout != "immersive":
            self.leaving_fullscreen = True
            self.a.win.unfullscreen()
        if layout == "immersive":
            if prev != "immersive":
                self.return_to = prev
            self.a.win.fullscreen()  # Wayland chooses the current monitor; other screens remain usable.
        self.capsule_return = transient and prev == "capsule"
        if layout in ("classic", "launcher"):
            self.full_mode = layout
        self.a.layout = layout
        if self.back_to_capsule:
            self.back_to_capsule.set_visible(self.capsule_return)
        for key, chk in self._layout_checks.items():
            chk.set_visible(key == layout)
        if layout == "immersive":
            self.immersive_btn.set_icon_name("view-restore-symbolic")
            self.immersive_btn.set_tooltip_text("退出沉浸全屏 (Esc)")
        else:
            self.immersive_btn.set_icon_name("view-fullscreen-symbolic")
            self.immersive_btn.set_tooltip_text("进入沉浸阅读 (Esc 返回)")

        self.a.send_btn.set_valign(Gtk.Align.CENTER if self.compact else Gtk.Align.END)
        self.a.win.set_resizable(layout in ("classic", "immersive"))
        self.ring.set_visible(self.compact)
        self.header.set_visible(not self.compact)
        self.a.mic_btn.set_visible(not self.compact)
        placeholder = "随时提问，或搜索应用" if layout == "capsule" else (
            "搜索应用、计算，或直接提问" if self.compact else self.a.default_placeholder_text
        )
        self.a.placeholder_lbl.set_text(placeholder)

        if self.compact:
            self.card.add_css_class("qc-surface")
            self.card.set_margin_top(12)
            self.card.set_margin_bottom(22)
            self.card.set_margin_start(16)
            self.card.set_margin_end(16)
        else:
            self.card.remove_css_class("qc-surface")
            self.card.set_margin_top(10)
            self.card.set_margin_bottom(16)
            self.card.set_margin_start(14)
            self.card.set_margin_end(14)
        if layout == "capsule":
            self.card.add_css_class("qc-capsule")
        else:
            self.card.remove_css_class("qc-capsule")
        if layout == "immersive":
            self.a.win.add_css_class("qc-immersive")
            self.card.set_halign(Gtk.Align.CENTER)
        else:
            self.a.win.remove_css_class("qc-immersive")
            self.card.set_halign(Gtk.Align.FILL)
            self.card.set_valign(Gtk.Align.FILL)
            self.card.set_size_request(-1, -1)

        if not self.compact:
            self.reading_bar.set_visible(False)
            self.restore_btn.set_visible(False)
        elif hasattr(self.a, "switcher_revealer") and not self.a.switcher_revealer.get_reveal_child():
            if hasattr(self.a, "model_pill_btn"):
                self.a.model_pill_btn.set_active(False)

        self.last_shape = None
        self.sync_shape()
        self.draft_changed()
        self.repair_anchor(anchor)
        if selection and self.a.win.get_mapped():
            gesture = self.user_gesture
            generation = self.generation
            frames = 0

            def fix_selection(*_):
                nonlocal frames
                frames += 1
                if (
                    tok != self.switch_token
                    or gesture != self.user_gesture
                    or generation != self.generation
                    or self.a.composing
                ):
                    self.selection_tick = 0
                    return False
                if not buf.get_has_selection():
                    buf.select_range(buf.get_iter_at_offset(selection[0]), buf.get_iter_at_offset(selection[1]))
                if frames < 3:
                    return True
                self.selection_tick = 0
                return False

            # Primary ownership changes may arrive just after a geometry update.
            # Observe at most three animation frames and never override a new gesture.
            self.selection_tick = self.a.win.add_tick_callback(fix_selection)
        if self.compact:
            self.ensure_catalog()
        return True

    def fullscreen_changed(self, win, _pspec):
        if self.leaving_fullscreen and not win.is_fullscreen():
            self.leaving_fullscreen = False
            self.last_shape = None
            self.sync_shape()

    def bounds(self):
        display = self.a.win.get_display()
        surface = self.a.win.get_surface()
        mon = display.get_monitor_at_surface(surface) if surface else None
        if not mon and display.get_monitors().get_n_items():
            mon = display.get_monitors().get_item(0)
        rect = mon.get_geometry() if mon else None
        return (max(190, rect.width - 32), max(160, int(rect.height * 0.78))) if rect else (692, 560)

    def _sync_expanded_class(self):
        expanded = self.compact and (
            self.card.has_css_class("qc-reading") or self.candidates.get_visible()
        )
        if expanded:
            self.card.add_css_class("qc-expanded")
        else:
            self.card.remove_css_class("qc-expanded")

    def sync_shape(self):
        a = self.a
        if not self.compact:
            self.more.set_visible(False)
            self.candidates.set_visible(False)
            self.reading_bar.set_visible(False)
            self.restore_btn.set_visible(False)
            self.card.remove_css_class("qc-expanded")
            a.send_btn.set_visible(True)
            a.chat_scroll.set_visible(True)
            a.chat_scroll.set_min_content_height(-1)
            a.chat_scroll.set_max_content_height(-1)
            a.chat_scroll.set_propagate_natural_height(False)
            a.chat_scroll.set_vexpand(True)
            if self.last_shape != "classic":
                a.win.set_default_size(*self.classic_size)
            self.last_shape = "classic"
            return

        has_reply_items = (
            a.chat_stream.get_first_child() is not None
            and a.chat_stream.get_first_child() is not getattr(a, "welcome_box", None)
        )
        if not has_reply_items:
            self.collapsed_reply = False
        show_reply = has_reply_items and not self.collapsed_reply

        if show_reply:
            self.card.add_css_class("qc-reading")
        else:
            self.card.remove_css_class("qc-reading")
        self.reading_bar.set_visible(show_reply)
        self.compact_incog_lbl.set_visible(bool(a.incognito))
        self.restore_btn.set_visible(has_reply_items and self.collapsed_reply)
        a.chat_scroll.set_visible(show_reply)
        self.more.set_visible(not a._get_input_text().strip() and not a.turn_busy)
        a.send_btn.set_visible(not self.more.get_visible())
        self._sync_expanded_class()

        count = self.children.get_n_items() if hasattr(self, "children") else 0
        shape = (self.a.layout, show_reply, has_reply_items and self.collapsed_reply, count)
        if self.last_shape != shape:
            self.last_shape = shape
            w, h = self.bounds()
            if a.layout == "immersive":
                a.chat_scroll.set_min_content_height(-1)
                a.chat_scroll.set_max_content_height(-1)
                a.chat_scroll.set_propagate_natural_height(False)
                a.chat_scroll.set_vexpand(True)
                self.card.set_size_request(min(740, w), -1)
                self.card.set_valign(Gtk.Align.FILL if show_reply else Gtk.Align.CENTER)
            else:
                base_w = 432 if a.layout == "capsule" else getattr(self, "launcher_width", 692)
                width = min(base_w, w)
                cap = min(160 if a.layout == "capsule" else 500, max(72, h - 116))
                a.chat_scroll.set_vexpand(False)
                a.chat_scroll.set_max_content_height(-1)
                a.chat_scroll.set_propagate_natural_height(False)
                # Measure only after a transcript row was added/removed or the
                # layout changed; long conversations use the cap without a scan.
                if show_reply and count > 8:
                    needed = cap
                elif show_reply:
                    needed = 28
                    child = a.chat_stream.get_first_child()
                    while child is not None and needed < cap:
                        role, text = getattr(child, "_qc_reading_size", ("detail", ""))
                        if role == "detail" or len(text) >= 1024:
                            needed = cap
                            break
                        if role == "active":
                            needed += 92
                        elif role == "error":
                            needed += 196
                        else:
                            lines = child.create_pango_layout(text)
                            lines.set_width(
                                max(120, min(width - 96, 380) if role == "question" else width - 96) * Pango.SCALE
                            )
                            lines.set_wrap(Pango.WrapMode.WORD_CHAR)
                            lines.set_font_description(Pango.FontDescription("Sans 11"))
                            _, pixels = lines.get_pixel_size()
                            needed += pixels + (28 if role == "question" else 76)
                        child = child.get_next_sibling()
                    needed = min(cap, max(96, needed))
                else:
                    needed = -1
                a.chat_scroll.set_min_content_height(needed)
                self.card.set_size_request(max(180, width - 32), -1)
                a.win.set_default_size(width, 1)

    def escape(self):
        if self.a.layout == "immersive" and self.return_to:
            back, self.return_to = self.return_to, None
            self.apply(back)
            return True
        if self.capsule_return:
            self.apply("capsule")
            return True
        return False

    def ensure_catalog(self):
        now = time.monotonic()
        if self.loading or now < self.retry_catalog_after or self.fresh():
            return
        self.loading = True

        def worker():
            try:
                res = self.rpc("quick_chat_catalog", {}, timeout=3)
                try:
                    default = Gio.AppInfo.get_default_for_uri_scheme("https")
                    browser_id = default.get_id() if default else None
                except Exception:
                    browser_id = None
                catalog = Catalog(res["result"], browser_id) if res.get("ok") else None
            except (OSError, ValueError, TypeError, KeyError):
                catalog = None

            def finish():
                self.loading = False
                self.catalog = catalog
                self.loaded = now
                self.retry_catalog_after = time.monotonic() + 0.5 if not self.fresh() else 0.0
                if self.compact and self.a.win.get_visible():
                    self.draft_changed()
                return False

            GLib.idle_add(finish)

        threading.Thread(target=worker, daemon=True).start()

    def fresh(self):
        return self.catalog is not None and time.monotonic() - self.loaded < self.catalog.valid_seconds

    def _resolve_app_icon(self, desktop_id):
        epoch = self.catalog.epoch if self.catalog else None
        if epoch != self._icon_cache_epoch:
            self._icon_cache.clear()
            self._icon_cache_epoch = epoch
        if desktop_id in self._icon_cache:
            return self._icon_cache[desktop_id]
        icon = None
        if GioUnix is not None and re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}\.desktop", desktop_id):
            try:
                info = GioUnix.DesktopAppInfo.new(desktop_id)
                if info is not None:
                    icon = info.get_icon()
            except Exception:
                icon = None
        if icon is None:
            stem = desktop_id.removesuffix(".desktop")
            display = self.a.win.get_display()
            theme = Gtk.IconTheme.get_for_display(display) if display else None
            if theme and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", stem) and theme.has_icon(stem):
                icon = stem
            else:
                icon = "application-x-executable-symbolic"
        self._icon_cache[desktop_id] = icon
        return icon

    def hide_choices(self):
        if self.render_source:
            GLib.source_remove(self.render_source)
            self.render_source = 0
        self.generation += 1
        self.selection = -1
        self.template_choices = []
        self.listed = []
        self.candidates.set_visible(False)
        self._sync_expanded_class()

    def draft_changed(self):
        self.hide_choices()
        q=self.a._get_input_text().strip()
        if not re.fullmatch(r"/[\w.-]{0,24}",q):
            self.prompt_rows=[];self.prompt_identity=None;self.prompt_loading=False
        if not self.compact or self.a.composing:
            return
        self.sync_shape()
        if not self.a.win.get_visible():
            return
        self.render_source = GLib.idle_add(self.render)

    def put(self, label, cb, info=None, icon=None, title_class="qc-choice-title", keycap=None, pixel_size=28):
        btn = Gtk.Button()
        btn.add_css_class("qc-choice-row")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        if icon is not None:
            if isinstance(icon, Gio.Icon):
                img = Gtk.Image.new_from_gicon(icon)
            else:
                img = Gtk.Image.new_from_icon_name(str(icon))
            img.set_pixel_size(pixel_size)
            row.append(img)
        title = Gtk.Label(label=label, xalign=0)
        title.add_css_class(title_class)
        title.set_hexpand(True)
        title.set_ellipsize(Pango.EllipsizeMode.END)
        row.append(title)
        if info:
            src = Gtk.Label(label=info, xalign=1)
            src.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            src.set_max_width_chars(30)
            src.add_css_class("dim-label")
            row.append(src)
        if keycap:
            cap = Gtk.Label(label=keycap)
            cap.add_css_class("qc-choice-keycap")
            cap.set_valign(Gtk.Align.CENTER)
            cap.set_halign(Gtk.Align.CENTER)
            cap.set_visible(False)
            btn._qc_keycap = cap
            row.append(cap)
        btn.set_child(row)
        btn.update_property([Gtk.AccessibleProperty.LABEL], [" · ".join(filter(None, (label, info)))])
        btn.connect("clicked", lambda *_: cb())
        self.candidates.append(btn)
        return btn

    def slash_options(self,q):
        if not re.fullmatch(r"/[\w.-]{0,24}",q):return None
        identity=(self.a.session_id,self.a.incognito)
        if self.prompt_identity!=identity:
            self.prompt_identity=identity;self.prompt_rows=[];self.prompt_loading=True
            def ready(items,_status):
                if self.prompt_identity!=identity:return
                self.prompt_rows=items;self.prompt_loading=False
                if self.a.win.get_visible():self.draft_changed()
            self.a._qc_load_templates(ready)
        return match_prompts(self.prompt_rows,q)

    def use_template(self,gen,q,item):
        if gen!=self.generation or self.a.composing or self.a.turn_busy or self.a._get_input_text().strip()!=q:
            return
        if self.prompt_identity!=(self.a.session_id,self.a.incognito):return
        self.hide_choices()
        self.a._set_input_text(item["prompt"])
        self.a.input_view.grab_focus()

    def render(self):
        self.render_source = 0
        self.a._clear_box(self.candidates)
        self.template_choices = []
        self.listed = []
        self.selection = -1
        if not self.compact or self.a.composing or self.a.turn_busy or not self.a.win.get_visible():
            return False
        q = self.a._get_input_text().strip()
        gen = self.generation
        if not q:
            self.candidates.set_visible(False)
            self._sync_expanded_class()
            return False
        slash=self.slash_options(q)
        if slash is not None:
            if self.prompt_loading:
                self.put("正在读取快捷模板…",lambda:None,icon="dialog-information-symbolic",pixel_size=18)
            else:
                for item in slash[:6]:
                    btn = self.put(item["label"],lambda i=item:self.use_template(gen,q,i),item["slash"]+" · 填入草稿",icon="starred-symbolic",keycap="↵",pixel_size=20)
                    self.template_choices.append((item, btn))
            self.candidates.set_visible(self.candidates.get_first_child() is not None)
            self._sync_expanded_class()
            return False
        calc, val = arithmetic(q)
        if calc:
            if val is not None:
                self.put(
                    "= " + val,
                    lambda: self.copy_calc(gen, val),
                    "回车复制",
                    icon="accessories-calculator-symbolic",
                    title_class="qc-calc-value",
                    pixel_size=22,
                )
            else:
                self.put(
                    "表达式无法计算",
                    lambda: None,
                    icon="dialog-warning-symbolic",
                    pixel_size=20,
                )
        else:
            if not self.fresh():
                self.ensure_catalog()
            visible = self.catalog.find(q) if self.fresh() else []
            counts = {}
            for row in visible:
                counts[row.title] = counts.get(row.title, 0) + 1
            for hit in visible:
                # Only core-authorized identity is actionable. Row index is never sent to RPC.
                icon = self._resolve_app_icon(hit.desktop_id)
                name_collision = counts.get(hit.title, 0) > 1
                secondary = hit.desktop_id if name_collision else hit.source
                btn = self.put(
                    hit.title,
                    lambda h=hit: self.launch(gen, h),
                    secondary,
                    icon,
                    keycap="↵",
                    pixel_size=28,
                )
                btn.set_tooltip_text(hit.source + " · " + hit.desktop_id)
                self.listed.append((hit, btn))
            if self.listed or self.app_query(q):
                if not self.listed:
                    self.put(
                        "未找到匹配应用" if self.catalog else "本机应用目录不可用",
                        lambda: None,
                        icon="dialog-information-symbolic",
                        pixel_size=18,
                    )
                sep = Gtk.Box()
                sep.add_css_class("qc-fallback-sep")
                self.candidates.append(sep)
                short_q = q if len(q) <= 22 else q[:20] + "…"
                self.put(
                    f"作为问题或口令发送「{short_q}」",
                    lambda: self.ask(gen, q),
                    "随问",
                    icon="system-search-symbolic",
                    pixel_size=18,
                )
        self.candidates.set_visible(self.candidates.get_first_child() is not None)
        self._sync_expanded_class()
        return False

    def ask(self, g, q):
        if self.generation == g and self.a._get_input_text().strip() == q and not self.a.turn_busy:
            self.collapsed_reply = False
            self.hide_choices()
            self.a._send_prompt(q)

    def copy_calc(self, gen, val):
        if gen == self.generation and val is not None:
            self.a._copy_text(val)
            self.short_notice(f"已复制 {val}")

    def key(self, key):
        if not self.compact or self.a.composing:
            return False
        choices = self.template_choices or self.listed
        if key in (Gdk.KEY_Up, Gdk.KEY_Down) and choices:
            if self.selection >= 0:
                prev_btn = choices[self.selection][1]
                prev_btn.remove_css_class("qc-selected")
                if getattr(prev_btn, "_qc_keycap", None) is not None:
                    prev_btn._qc_keycap.set_visible(False)
            if self.selection >= 0:
                self.selection = (self.selection + (1 if key == Gdk.KEY_Down else -1)) % len(choices)
            else:
                self.selection = 0 if key == Gdk.KEY_Down else len(choices) - 1
            cur_btn = choices[self.selection][1]
            cur_btn.add_css_class("qc-selected")
            if getattr(cur_btn, "_qc_keycap", None) is not None:
                cur_btn._qc_keycap.set_visible(True)
            return True
        return False

    @staticmethod
    def app_query(q):
        return q.startswith(("打开", "启动")) or bool(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,45}", q))

    def submit(self, explicit_send=False):
        if self.a.turn_busy or self.a.composing:
            return False
        q = self.a._get_input_text().strip()
        slash=self.slash_options(q)
        if slash is not None:
            if self.prompt_loading:
                self.short_notice("正在读取模板，请稍后选择")
                return True
            if not explicit_send and 0 <= self.selection < len(self.template_choices):
                self.use_template(self.generation, q, self.template_choices[self.selection][0])
                return True
            exact=[x for x in slash if x["slash"]==q.lower()]
            if not exact and len(slash)==1 and q!="/":
                exact=slash
            if len(exact)==1:
                self.use_template(self.generation,q,exact[0]);return True
            if slash and not explicit_send:
                self.a._qc_insert_template();return True
        if not self.compact:
            return False
        if self.render_source:
            GLib.source_remove(self.render_source)
            self.render_source = 0
            self.render()
        calc, val = arithmetic(q)
        if calc:
            self.copy_calc(self.generation, val)
            return True
        # The visible Send button always submits the draft as a question or
        # classic command; arrows/row click explicitly select local launch.
        if explicit_send:
            self.hide_choices()
            return False
        if self.listed and self.selection >= 0:
            self.launch(self.generation, self.listed[self.selection][0])
            return True
        # An exact app name (or explicit "open" verb with matches) can focus
        # a candidate once; substring/pinyin matches never silently consume
        # an ordinary conversational Enter. With no match, use the guarded
        # legacy intent path, not an unconfirmed local launch.
        exact = norm(strip_open(q))
        explicit_open = strip_open(q) != q
        if self.listed and (explicit_open or any(exact in h.exact for h,_ in self.listed)):
            self.key(Gdk.KEY_Down)
            return True
        self.hide_choices()
        return False

    def launch(self, gen, hit):
        if gen != self.generation or self.flight or not self.catalog or not any(h is hit for h, _ in self.listed):
            return
        if not self.fresh():
            self.hide_choices()
            self.ensure_catalog()
            self.launch_hint("候选已过期 · 请重新选择", "launch_failed",uuid.uuid4().hex)
            return
        if self.verification:
            self.verify(None)
            return
        mode = self.a.security_posture.get("security_mode")
        if self.a.incognito or mode not in ("balanced", "developer") or self.a.security_posture.get("read_only"):
            self.launch_hint("当前权限仅可搜索 · 未请求启动", "launch_failed",uuid.uuid4().hex)
            return
        req = {"request_id": uuid.uuid4().hex, "epoch": self.catalog.epoch, "desktop_id": hit.desktop_id}
        context=display_context(Gdk.Display.get_default())
        if context is not None:
            req["display_context"]=context
        self.dispatch(req, False)

    def _remove_notice_timer(self, attr):
        source = getattr(self, attr, 0)
        if source:
            GLib.source_remove(source)
            setattr(self, attr, 0)

    def launch_hint(self,label,state,request_id):
        notifier=getattr(self.a,"quick_notifications",None)
        sent=notifier and notifier.event("app-"+request_id,state,hidden=not self.a.win.get_visible(),
            private=bool(self.a.incognito),foreground_error=True)
        if sent:
            self._remove_notice_timer("notice_source")
            self.notice.set_visible(False)
        else:
            self.short_notice(label)

    def short_notice(self, label, duration=2800):
        self._remove_notice_timer("notice_source")
        self.notice.set_sensitive(True)
        self.notice.set_label(label)
        self.notice.set_visible(True)
        def clear():
            self.notice_source = 0
            if not self.flight and not self.verification:
                self.notice.set_visible(False)
            return False
        self.notice_source = GLib.timeout_add(duration, clear)

    def verify(self, _btn):
        if self.verification and not self.flight:
            self._remove_notice_timer("verify_source")
            self.dispatch(self.verification, True)
        elif not self.flight:
            self._remove_notice_timer("notice_source")
            self.notice.set_visible(False)

    def dispatch(self, req, read):
        if self.flight:
            return
        if not read:
            self.verify_deadline = time.monotonic() + 5.0
            self.launch_generation = self.generation
        self._remove_notice_timer("notice_source")
        self.flight = req
        self.notice.set_label("正在核验…" if read else "正在请求启动…")
        self.notice.set_sensitive(False)
        self.notice.set_visible(True)

        def worker():
            try:
                params = {k: req[k] for k in ("epoch","request_id")} if read else dict(req)
                rep = self.rpc("quick_chat_launch_status" if read else "quick_chat_launch", params, timeout=4)
                result = rep.get("result") or {}
                st = result.get("status", "unknown")
                terminal = result.get("terminal")
            except Exception:
                st, terminal = "unknown", None

            def done():
                self.flight = None
                self._remove_notice_timer("verify_source")
                # Legacy core may omit terminal: only allow bounded read-only
                # receipt polling, never reissue the launch in any circumstance.
                pending = st in ("pending","requested_unverified") and terminal is not True
                if pending and time.monotonic() < self.verify_deadline:
                    self.verification = req
                    self.notice.set_label("请求已发 · 正在确认")
                    self.notice.set_sensitive(True)
                    def read_once():
                        self.verify_source = 0
                        if self.verification is req and not self.flight:
                            self.dispatch(req, True)
                        return False
                    delay = max(50,min(1100,int((self.verify_deadline-time.monotonic())*1000)))
                    self.verify_source = GLib.timeout_add(delay,read_once)
                    return False
                self.verification = None
                outcome = st if st in ("verified","failed","denied","unavailable","unverifiable","unknown") else "unverifiable"
                label = {
                    "verified": "已确认应用窗口",
                    "unverifiable": "启动请求已结束 · 未能确认应用窗口",
                    "unknown": "启动结果未知 · 未重新发送",
                    "failed": "应用启动失败",
                    "denied": "未获准启动",
                    "unavailable": "应用不可用",
                }[outcome]
                self.notice.set_tooltip_text(label)
                self.launch_hint(label, "launch_verified" if outcome=="verified" else "launch_unverified" if outcome in ("unknown","unverifiable") else "launch_failed",req["request_id"])
                # Clear only the same original draft; a user may already be
                # writing a different question during verification.
                if outcome=="verified" and self.generation==self.launch_generation and self.a.win.get_visible():
                    self.a._set_input_text("")
                    self.a._hide_window()
                return False

            GLib.idle_add(done)

        threading.Thread(target=worker, daemon=True).start()
