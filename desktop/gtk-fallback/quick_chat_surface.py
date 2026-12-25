"""Optional independent GTK surface, composed around the existing turn editor and chat log."""
from pathlib import Path
import re
import time
import uuid
import threading
from gi.repository import Gdk, GLib, Gtk, Pango
from quick_chat_search import Catalog, arithmetic, norm, strip_open


class QuickSurface:
    def __init__(self, app, rpc, settings, card, header, bar):
        self.a, self.rpc, self.open_settings = app, rpc, settings
        self.card, self.header = card, header
        self.catalog = None
        self.loaded = 0.0
        self.loading = False
        self.generation = 0
        self.selection = -1
        self.listed = []
        self.flight = None
        self.verification = None
        self.render_source = 0
        self.last_shape = None
        self.ring = Gtk.Button()
        img = Gtk.Image.new_from_file(str(Path(__file__).with_name("quick-chat-ring.svg")))
        img.set_pixel_size(26)
        self.ring.set_child(img)
        self.ring.set_tooltip_text("随问设置")
        self.ring.update_property([Gtk.AccessibleProperty.LABEL],["随问设置"])
        self.ring.connect("clicked",lambda *_:settings("interaction"))
        self.ring.add_css_class("qc-icon")
        bar.prepend(self.ring)
        self.more = Gtk.MenuButton(icon_name="list-add-symbolic")
        self.more.add_css_class("qc-icon")
        self.more.set_tooltip_text("更多操作")
        self.more.update_property([Gtk.AccessibleProperty.LABEL],["更多操作"])
        self.pop = Gtk.Popover()
        self.menubox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=3)
        for name,act in (("新建会话",app.start_new_session),("附加剪贴板",app._capture_clipboard_context),("语音输入",lambda:app.on_mic_clicked(None)),("经典工具",lambda:self.apply("classic")),("交互设置",lambda:settings("interaction"))):
            def chosen(_btn,cb=act):
                self.pop.popdown()
                cb()
            b=Gtk.Button(label=name)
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
        app.chat_stream.observe_children().connect("items-changed",lambda *_:self.sync_shape())

    @property
    def compact(self):
        return self.a.layout != "classic"

    def apply(self, layout):
        if self.a.composing or layout not in ("launcher","classic"):
            return False
        self.a.layout=layout
        self.ring.set_visible(self.compact)
        self.header.set_visible(not self.compact)
        self.a.mic_btn.set_visible(not self.compact)
        self.a.placeholder_lbl.set_text("搜索应用，或直接提问" if self.compact else self.a.default_placeholder_text)
        if self.compact: self.card.add_css_class("qc-surface")
        else: self.card.remove_css_class("qc-surface")
        self.last_shape=None
        self.sync_shape()
        self.draft_changed()
        if self.compact: self.ensure_catalog()
        return True

    def sync_shape(self):
        a=self.a
        if not self.compact:
            self.more.set_visible(False)
            a.send_btn.set_visible(True)
            a.chat_scroll.set_visible(True)
            if self.last_shape != "classic": a.win.set_default_size(480,640)
            self.last_shape="classic"
            return
        has_reply=a.chat_stream.get_first_child() is not None and a.chat_stream.get_first_child() is not getattr(a,"welcome_box",None)
        a.chat_scroll.set_visible(has_reply)
        self.more.set_visible(not a._get_input_text().strip() and not a.turn_busy)
        a.send_btn.set_visible(not self.more.get_visible())
        shape=(self.a.layout,has_reply)
        if self.last_shape != shape:
            self.last_shape=shape
            a.win.set_default_size(680,420 if has_reply else 1)

    def ensure_catalog(self):
        if self.loading or (self.catalog and time.monotonic()-self.loaded<90): return
        self.loading=True
        def worker():
            try:
                res=self.rpc("quick_chat_catalog",{},timeout=3)
                catalog=Catalog(res["result"]) if res.get("ok") else None
            except (OSError,ValueError,TypeError,KeyError): catalog=None
            def finish():
                self.loading=False
                self.catalog=catalog
                self.loaded=time.monotonic()
                if self.compact and self.a.win.get_visible(): self.draft_changed()
                return False
            GLib.idle_add(finish)
        threading.Thread(target=worker,daemon=True).start()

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
            for hit in self.catalog.find(q) if self.catalog else ():
                # Only core-authorized identity is actionable. Row index is never sent to RPC.
                btn=self.put(hit.title,lambda h=hit:self.launch(gen,h),hit.desktop_id, "application-x-executable-symbolic")
                self.listed.append((hit,btn))
            if self.listed or self.app_query(q):
                if not self.listed:
                    self.put("没有匹配应用" if self.catalog else "本机应用目录不可用",lambda:None)
                self.put("作为问题发送",lambda:self.ask(gen,q),"Enter" if not self.listed else None)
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
            exact=[(h,b) for h,b in self.listed if norm(strip_open(q)) in h.exact]
            if self.selection>=0: self.launch(self.generation,self.listed[self.selection][0])
            elif len(exact)==1: self.launch(self.generation,exact[0][0])
            else: self.key(Gdk.KEY_Down)
            return True
        return self.app_query(q) and self.candidates.get_visible()

    def launch(self,gen,hit):
        if gen!=self.generation or self.flight or not self.catalog or not any(h is hit for h,_ in self.listed): return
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
