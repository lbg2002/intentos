"""Optional independent GTK surface, composed around the existing turn editor and chat log."""
from pathlib import Path
import re
import time
import uuid
import threading
from gi.repository import Gdk, Gio, GLib, Gtk, Pango
from quick_chat_search import Catalog, arithmetic, norm, strip_open


# Settings reads literal declarations without importing GTK or activating a window.
# Opt-in client support, NOT an L3/L4 certification or a new installation default.
QUICK_CHAT_LAYOUT_CONTRACT = 1
QUICK_CHAT_PERSISTABLE_LAYOUTS = ("launcher", "classic", "immersive", "capsule")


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
        self.listed = []
        self.flight = None
        self.verification = None
        self.render_source = 0
        self.last_shape = None
        self.classic_size = (480,640)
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
        keys=Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed",self.note_gesture)
        app.win.add_controller(keys)
        click=Gtk.GestureClick()
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed",self.note_gesture)
        app.win.add_controller(click)
        self.ring = Gtk.Button()
        img = Gtk.Image.new_from_file(str(Path(__file__).with_name("quick-chat-ring.svg")))
        img.set_pixel_size(26)
        self.ring.set_child(img)
        self.ring.set_tooltip_text("随问设置")
        self.ring.update_property([Gtk.AccessibleProperty.LABEL],["随问设置"])
        self.ring.connect("clicked",lambda *_:self.show_settings())
        self.ring.add_css_class("qc-icon")
        bar.prepend(self.ring)
        self.more = Gtk.MenuButton(icon_name="list-add-symbolic")
        self.more.add_css_class("qc-icon")
        self.more.set_tooltip_text("更多操作")
        self.more.update_property([Gtk.AccessibleProperty.LABEL],["更多操作"])
        self.pop = Gtk.Popover()
        self.menubox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=3)
        optional=[]
        for name,method in (("快捷提示","_qc_insert_template"),("选择文件引用","_qc_choose_hint_file")):
            action=getattr(app,method,None)
            if action: optional.append((name,action))
        self.back_to_capsule=None
        for name,act in (*optional,("新建会话",app.start_new_session),("附加剪贴板",app._capture_clipboard_context),("语音输入",lambda:app.on_mic_clicked(None)),("经典工具",lambda:self.apply("classic")),("返回胶囊",lambda:self.apply("capsule")),("交互设置",self.show_settings)):
            def chosen(_btn,cb=act):
                self.pop.popdown()
                cb()
            b=Gtk.Button(label=name)
            if name=="返回胶囊":
                self.back_to_capsule=b
                b.set_visible(False)
            b.connect("clicked",chosen)
            self.menubox.append(b)
        self.pop.set_child(self.menubox)
        self.more.set_popover(self.pop)
        bar.append(self.more)
        self.candidates=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=2)
        self.candidates.add_css_class("qc-choices")
        card.append(self.candidates)
        self.notice=Gtk.Button()
        self.notice.add_css_class("flat")
        self.notice.connect("clicked",self.verify)
        card.append(self.notice)
        self.ring.set_visible(False)
        self.more.set_visible(False)
        self.candidates.set_visible(False)
        self.notice.set_visible(False)
        # Existing controls and the same GtkTextBuffer remain alive on every switch.
        app.win.connect("notify::is-active", self.on_active)
        self.leaving_fullscreen=False
        app.win.connect("notify::fullscreened",self.fullscreen_changed)
        app.win.connect("unmap",lambda *_:self.drop_anchor())
        self.children=app.chat_stream.observe_children()
        self.children.connect("items-changed",lambda *_:self.sync_shape())

    @property
    def compact(self):
        return self.a.layout != "classic"

    def show_settings(self):
        self.settings_open=True
        try: self.external_settings("interaction")
        except OSError: self.settings_open=False

    def on_active(self, win, _spec):
        if win.is_active():
            self.focused=True
            self.settings_open=False
            return
        if (self.focused and self.auto_hide and self.compact and win.get_visible()
                and not self.a.composing and not self.settings_open and not self.pop.get_visible()
                and not any(w is not win and w.get_transient_for() is win for w in self.a.get_windows())):
            self.a._hide_window()
        self.focused=False

    def prefs(self,req_layout,module_rpc):
        self.pref_ticket+=1
        # An already-open draft/turn keeps its chosen presentation on a hot
        # toggle. Only first launch or an explicit settings "default" reloads it.
        self.restore_default=req_layout=="default" or (req_layout is None and self.pref_ticket==1)
        if not self.restore_default:
            self.apply(req_layout)
        if not self.pref_busy and (req_layout=="default" or time.monotonic()-self.pref_time>60):
            self.pref_busy=True
            def worker():
                try:
                    response=module_rpc("config_center","get_domain",{"domain_key":"interaction_config"},timeout=2)
                    data=response["result"]["data"] if response.get("ok") else None
                except Exception: data=None
                def finish():
                    self.pref_busy=False
                    if isinstance(data,dict):
                        self.pref_data=data
                        self.pref_time=time.monotonic()
                    if self.a.win.get_visible():
                        self.apply_prefs()
                    return False
                GLib.idle_add(finish)
            threading.Thread(target=worker,daemon=True).start()
        elif not self.pref_busy:
            self.apply_prefs()

    def apply_prefs(self):
        cfg=self.pref_data
        self.auto_hide=(cfg.get("auto_hide_on_focus_loss") is True)
        if cfg.get("quick_chat_blur")=="off": self.card.add_css_class("qc-opaque")
        else: self.card.remove_css_class("qc-opaque")
        notifier=getattr(self.a,"quick_notifications",None)
        if notifier: notifier.enabled=cfg.get("quick_chat_notifications") is True
        # Never change global GTK animation settings, other applications, or the desktop.
        reduced=cfg.get("quick_chat_motion")=="reduced" or not Gtk.Settings.get_default().get_property("gtk-enable-animations")
        for rev in (self.a.memory_revealer,self.a.security_revealer,self.a.switcher_revealer):
            rev.set_transition_duration(0 if reduced else 150)
        if cfg.get("theme") in ("light","dark"):
            self.a._apply_theme(cfg["theme"]=="light")
        if self.restore_default:
            mode=cfg.get("quick_chat_layout")
            self.apply(mode if mode in ("classic","launcher","capsule","immersive") else "classic")

    def note_gesture(self,*_):
        self.user_gesture+=1
        return False

    def drop_anchor(self):
        if self.selection_tick:
            self.a.win.remove_tick_callback(self.selection_tick); self.selection_tick=0
        if self.anchor_tick:
            self.a.win.remove_tick_callback(self.anchor_tick); self.anchor_tick=0

    def remember_anchor(self):
        self.drop_anchor()
        adj=self.a.chat_scroll.get_vadjustment()
        if not self.a.win.get_mapped() or not self.a.chat_scroll.get_visible() or adj.get_value()<1 or adj.get_upper()-adj.get_page_size()-adj.get_value()<36: return None
        y=adj.get_value()
        row=self.a.chat_stream.get_first_child()
        while row is not None:
            r=row.get_allocation()
            if r.y+r.height>y:
                return row, (y-r.y)/max(1,r.height)
            row=row.get_next_sibling()
        return None

    def repair_anchor(self, anchor):
        if not anchor or not self.a.win.get_mapped(): return
        row, fraction=anchor
        # One post-layout pass; no permanent frames or allocation->resize feedback.
        frames=0
        def tick(*_):
            nonlocal frames
            frames+=1
            if frames<2:return True
            self.anchor_tick=0
            if row.get_parent() is self.a.chat_stream:
                r=row.get_allocation()
                self.a.chat_scroll.get_vadjustment().set_value(r.y+fraction*r.height)
            return False
        self.anchor_tick=self.a.win.add_tick_callback(tick)

    def apply(self, layout, transient=False):
        if layout not in ("launcher","classic","immersive","capsule"): return False
        if self.a.composing:
            self.pending_layout=layout
            return False
        self.pending_layout=None
        prev=self.a.layout
        if prev==layout and self.last_shape is not None: return True
        anchor=self.remember_anchor()
        self.switch_token+=1
        tok=self.switch_token
        buf=self.a.input_buf
        selected=buf.get_selection_bounds()
        if selected:
            selection=(buf.get_iter_at_mark(buf.get_insert()).get_offset(),
                       buf.get_iter_at_mark(buf.get_selection_bound()).get_offset())
        else:
            selection=None
        if prev=="classic" and self.a.win.get_mapped() and self.a.win.get_width()>0 and self.a.win.get_height()>0:
            self.classic_size=(max(360,self.a.win.get_width()),max(280,self.a.win.get_height()))
        if prev=="immersive" and layout!="immersive":
            self.leaving_fullscreen=True
            self.a.win.unfullscreen()
        if layout=="immersive":
            if prev!="immersive": self.return_to=prev
            self.a.win.fullscreen() # Wayland chooses the current monitor; other screens remain usable.
        self.capsule_return=(transient and prev=="capsule")
        if layout in ("classic","launcher"): self.full_mode=layout
        self.a.layout=layout
        if self.back_to_capsule: self.back_to_capsule.set_visible(self.capsule_return)
        self.a.send_btn.set_valign(Gtk.Align.CENTER if self.compact else Gtk.Align.END)
        self.a.win.set_resizable(layout in ("classic","immersive"))
        self.ring.set_visible(self.compact)
        self.header.set_visible(not self.compact)
        self.a.mic_btn.set_visible(not self.compact)
        self.a.placeholder_lbl.set_text("搜索应用，或直接提问" if self.compact else self.a.default_placeholder_text)
        if self.compact: self.card.add_css_class("qc-surface")
        else: self.card.remove_css_class("qc-surface")
        if layout=="immersive":
            self.a.win.add_css_class("qc-immersive")
            self.card.set_halign(Gtk.Align.CENTER)
        else:
            self.a.win.remove_css_class("qc-immersive")
            self.card.set_halign(Gtk.Align.FILL)
            self.card.set_valign(Gtk.Align.FILL)
            self.card.set_size_request(-1,-1)
        self.last_shape=None
        self.sync_shape()
        self.draft_changed()
        self.repair_anchor(anchor)
        if selection and self.a.win.get_mapped():
            gesture=self.user_gesture
            generation=self.generation
            frames=0
            def fix_selection(*_):
                nonlocal frames
                frames+=1
                if tok!=self.switch_token or gesture!=self.user_gesture or generation!=self.generation or self.a.composing:
                    self.selection_tick=0
                    return False
                if not buf.get_has_selection():
                    buf.select_range(buf.get_iter_at_offset(selection[0]),buf.get_iter_at_offset(selection[1]))
                if frames<3: return True
                self.selection_tick=0
                return False
            # Primary ownership changes may arrive just after a geometry update.
            # Observe at most three animation frames and never override a new gesture.
            self.selection_tick=self.a.win.add_tick_callback(fix_selection)
        if self.compact: self.ensure_catalog()
        return True

    def fullscreen_changed(self, win, _pspec):
        if self.leaving_fullscreen and not win.is_fullscreen():
            self.leaving_fullscreen=False
            self.last_shape=None
            self.sync_shape()

    def bounds(self):
        display=self.a.win.get_display()
        surface=self.a.win.get_surface()
        mon=display.get_monitor_at_surface(surface) if surface else None
        if not mon and display.get_monitors().get_n_items():
            mon=display.get_monitors().get_item(0)
        rect=mon.get_geometry() if mon else None
        return (max(190,rect.width-32),max(160,int(rect.height*.75))) if rect else (680,540)

    def sync_shape(self):
        a=self.a
        if not self.compact:
            self.more.set_visible(False)
            self.candidates.set_visible(False)
            a.send_btn.set_visible(True)
            a.chat_scroll.set_visible(True)
            a.chat_scroll.set_min_content_height(-1)
            a.chat_scroll.set_max_content_height(-1)
            a.chat_scroll.set_propagate_natural_height(False)
            a.chat_scroll.set_vexpand(True)
            if self.last_shape != "classic": a.win.set_default_size(*self.classic_size)
            self.last_shape="classic"
            return
        has_reply=a.chat_stream.get_first_child() is not None and a.chat_stream.get_first_child() is not getattr(a,"welcome_box",None)
        if has_reply: self.card.add_css_class("qc-reading")
        else: self.card.remove_css_class("qc-reading")
        a.chat_scroll.set_visible(has_reply)
        self.more.set_visible(not a._get_input_text().strip() and not a.turn_busy)
        a.send_btn.set_visible(not self.more.get_visible())
        count=self.children.get_n_items() if hasattr(self,"children") else 0
        shape=(self.a.layout,has_reply,count)
        if self.last_shape != shape:
            self.last_shape=shape
            w,h=self.bounds()
            if a.layout=="immersive":
                a.chat_scroll.set_min_content_height(-1)
                a.chat_scroll.set_max_content_height(-1)
                a.chat_scroll.set_propagate_natural_height(False)
                a.chat_scroll.set_vexpand(True)
                self.card.set_size_request(min(760,w),-1)
                self.card.set_valign(Gtk.Align.FILL if has_reply else Gtk.Align.CENTER)
            else:
                width=min(418 if a.layout=="capsule" else 680,w)
                cap=min(150 if a.layout=="capsule" else 425,max(64,h-86))
                a.chat_scroll.set_vexpand(False)
                a.chat_scroll.set_max_content_height(-1)
                a.chat_scroll.set_propagate_natural_height(False)
                # Measure only after a transcript row was added/removed or the
                # layout changed; long conversations use the cap without a scan.
                if has_reply and count>8:
                    needed=cap
                elif has_reply:
                    # GTK can report conflicting min/natural heights when probing a
                    # live box of inline approval controls at a hypothetical width.
                    # Measure bounded plain text using its actual Pango context;
                    # complex approval/tool cards always get the full viewport.
                    needed=24
                    child=a.chat_stream.get_first_child()
                    while child is not None and needed<cap:
                        role,text=getattr(child,"_qc_reading_size",("detail",""))
                        if role=="detail" or len(text)>=1024:
                            needed=cap
                            break
                        if role=="active":
                            needed+=120
                        else:
                            lines=child.create_pango_layout(text)
                            lines.set_width(max(120,min(width-70,365) if role=="question" else width-80)*Pango.SCALE)
                            lines.set_wrap(Pango.WrapMode.WORD_CHAR)
                            lines.set_font_description(Pango.FontDescription("Sans 12"))
                            _,pixels=lines.get_pixel_size()
                            needed+=pixels+(26 if role=="question" else 66)
                        child=child.get_next_sibling()
                    needed=min(cap,max(90,needed))
                else:
                    needed=-1
                a.chat_scroll.set_min_content_height(needed)
                self.card.set_size_request(max(160,width-12),-1)
                a.win.set_default_size(width,1)

    def escape(self):
        if self.a.layout=="immersive" and self.return_to:
            back,self.return_to=self.return_to,None
            self.apply(back); return True
        if self.capsule_return:
            self.apply("capsule"); return True
        return False

    def ensure_catalog(self):
        now=time.monotonic()
        if self.loading or now<self.retry_catalog_after or self.fresh(): return
        self.loading=True
        def worker():
            try:
                res=self.rpc("quick_chat_catalog",{},timeout=3)
                try:
                    default=Gio.AppInfo.get_default_for_uri_scheme("https")
                    browser_id=default.get_id() if default else None
                except Exception:
                    browser_id=None
                catalog=Catalog(res["result"],browser_id) if res.get("ok") else None
            except (OSError,ValueError,TypeError,KeyError): catalog=None
            def finish():
                self.loading=False
                self.catalog=catalog
                # Deduct worst-case request/processing time; don't reuse an epoch
                # beyond what the core issued, even if the editor remained open.
                self.loaded=now
                self.retry_catalog_after=time.monotonic()+0.5 if not self.fresh() else 0.0
                if self.compact and self.a.win.get_visible(): self.draft_changed()
                return False
            GLib.idle_add(finish)
        threading.Thread(target=worker,daemon=True).start()

    def fresh(self):
        return self.catalog is not None and time.monotonic()-self.loaded<self.catalog.valid_seconds

    def hide_choices(self):
        if self.render_source: GLib.source_remove(self.render_source); self.render_source=0
        self.generation+=1
        self.selection=-1
        self.listed=[]
        self.candidates.set_visible(False)

    def draft_changed(self):
        self.hide_choices()
        if not self.compact or self.a.composing: return
        self.sync_shape()
        if not self.a.win.get_visible(): return
        self.render_source=GLib.idle_add(self.render)

    def put(self, label, cb, info=None, icon=None):
        btn=Gtk.Button()
        row=Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=12)
        if icon:
            img=Gtk.Image.new_from_icon_name(icon); img.set_pixel_size(24); row.append(img)
        title=Gtk.Label(label=label,xalign=0)
        title.set_hexpand(True); title.set_ellipsize(Pango.EllipsizeMode.END); row.append(title)
        if info:
            src=Gtk.Label(label=info,xalign=1)
            src.set_ellipsize(Pango.EllipsizeMode.MIDDLE); src.set_max_width_chars(20); src.add_css_class("dim-label"); row.append(src)
        btn.set_child(row); btn.update_property([Gtk.AccessibleProperty.LABEL],[" · ".join(filter(None,(label,info)))])
        btn.connect("clicked",lambda *_:cb())
        self.candidates.append(btn)
        return btn

    def render(self):
        self.render_source=0
        self.a._clear_box(self.candidates)
        self.listed=[]; self.selection=-1
        if not self.compact or self.a.composing or self.a.turn_busy or not self.a.win.get_visible(): return False
        q=self.a._get_input_text().strip(); gen=self.generation
        if not q: self.candidates.set_visible(False); return False
        calc,val=arithmetic(q)
        if calc:
            self.put("＝ "+val if val is not None else "无效表达式",lambda:self.copy_calc(gen,val),"复制" if val is not None else None)
        else:
            if not self.fresh(): self.ensure_catalog()
            visible=self.catalog.find(q) if self.fresh() else []
            for hit in visible:
                # Only core-authorized identity is actionable. Row index is never sent to RPC.
                icon=hit.desktop_id.removesuffix(".desktop")
                theme=Gtk.IconTheme.get_for_display(self.a.win.get_display())
                if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}",icon) or not theme.has_icon(icon):
                    icon="view-app-grid-symbolic"
                name_collision=sum(row.title==hit.title for row in visible)>1
                secondary=hit.desktop_id if name_collision else hit.source
                btn=self.put(hit.title,lambda h=hit:self.launch(gen,h),secondary,icon)
                btn.set_tooltip_text(hit.source+" · "+hit.desktop_id)
                self.listed.append((hit,btn))
            if self.listed or self.app_query(q):
                if not self.listed:
                    self.put("没有匹配应用" if self.catalog else "本机应用目录不可用",lambda:None)
                self.put("作为问题或原有口令发送",lambda:self.ask(gen,q),"随问")
        self.candidates.set_visible(self.candidates.get_first_child() is not None)
        return False

    def ask(self,g,q):
        if self.generation==g and self.a._get_input_text().strip()==q and not self.a.turn_busy:
            self.hide_choices(); self.a._send_prompt(q)

    def copy_calc(self,gen,val):
        if gen==self.generation and val is not None: self.a._copy_text(val)

    def key(self,key):
        if not self.compact or self.a.composing: return False
        if key in (Gdk.KEY_Up,Gdk.KEY_Down) and self.listed:
            if self.selection>=0: self.listed[self.selection][1].remove_css_class("qc-selected")
            self.selection=(self.selection+(1 if key==Gdk.KEY_Down else -1))%len(self.listed) if self.selection>=0 else (0 if key==Gdk.KEY_Down else len(self.listed)-1)
            self.listed[self.selection][1].add_css_class("qc-selected")
            return True
        return False

    @staticmethod
    def app_query(q):
        return q.startswith(("打开","启动")) or bool(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,45}",q))

    def submit(self):
        if not self.compact or self.a.turn_busy or self.a.composing: return False
        q=self.a._get_input_text().strip()
        if self.render_source: GLib.source_remove(self.render_source); self.render_source=0; self.render()
        calc,val=arithmetic(q)
        if calc: self.copy_calc(self.generation,val); return True
        if self.listed:
            # A locally-defined phrase can share an app's exact name. Select once;
            # a second Enter, or an explicit row click, is the only launch intent.
            if self.selection>=0: self.launch(self.generation,self.listed[self.selection][0])
            else: self.key(Gdk.KEY_Down)
            return True
        return self.app_query(q) and self.candidates.get_visible()

    def launch(self,gen,hit):
        if gen!=self.generation or self.flight or not self.catalog or not any(h is hit for h,_ in self.listed): return
        if not self.fresh():
            self.hide_choices()
            self.ensure_catalog()
            self.notice.set_label("候选已过期 · 请重新选择")
            self.notice.set_visible(True)
            return
        if self.verification and self.verification.get("desktop_id")==hit.desktop_id:
            self.verify(None)
            return
        mode=self.a.security_posture.get("security_mode")
        if self.a.incognito or mode not in ("balanced","developer") or self.a.security_posture.get("read_only"):
            self.notice.set_label("当前权限仅可搜索 · 未请求启动")
            self.notice.set_visible(True)
            return
        req={"request_id":uuid.uuid4().hex,"epoch":self.catalog.epoch,"desktop_id":hit.desktop_id}
        self.dispatch(req,False)

    def verify(self,_btn):
        if self.verification and not self.flight: self.dispatch(self.verification,True)

    def dispatch(self,req,read):
        if self.flight: return
        self.flight=req
        gen=self.generation
        self.notice.set_label("正在核验…" if read else "正在请求启动…"); self.notice.set_visible(True)
        def worker():
            try:
                params={k:v for k,v in req.items() if not read or k!="desktop_id"}
                rep=self.rpc("quick_chat_launch_status" if read else "quick_chat_launch",params,timeout=4)
                result=rep.get("result") or {}
                st=result.get("status","unknown"); msg=result.get("message") or rep.get("error")
            except Exception: st,msg="unknown",None
            def done():
                self.flight=None
                self.verification=req if st in ("unknown","pending","requested_unverified") else None
                label={"unknown":"状态未知","requested_unverified":"启动请求已发，待核验","verified":"已核验启动","failed":"启动失败","denied":"未获准启动","unavailable":"不可用","pending":"请求处理中"}.get(st,"状态未知")
                self.notice.set_label(label+(" · 点击核验" if self.verification else ""))
                self.notice.set_tooltip_text(str(msg or label)[:256])
                if st in ("requested_unverified","verified") and not read and self.generation==gen and self.a.win.get_visible():
                    self.a._set_input_text(""); self.a._hide_window()
                return False
            GLib.idle_add(done)
        threading.Thread(target=worker,daemon=True).start()
