"""On-demand, local-only document preview; each read needs a fresh reviewed ticket."""
from __future__ import annotations

import threading
from pathlib import Path

from private_assistant_views import button, text


def _unwrap(response):
    if not isinstance(response, dict) or response.get("ok") is not True:
        return {}
    value = response.get("result")
    return value if isinstance(value, dict) else {}


def reviewed_text(s):
    # Show invisible control/direction characters explicitly in consent text.
    return "".join(f"\\u{ord(c):04x}" if (ord(c)<32 or ord(c)==127 or
        0x202a<=ord(c)<=0x202e or 0x2066<=ord(c)<=0x2069) else c for c in s)


def add_local_document_panel(app, Gtk, GLib, page, ui):
    card = app._make_card("单文件本地阅读")
    card.append(text(Gtk, "按需选择 TXT、Markdown 或 DOCX，仅限已生效的授权目录中的本机常规文件，每次读取都需独立确认。不向模型发送、不建立索引、不保存授权。PDF 正文暂不支持。", True))
    choose = button(Gtk, "选择文件…")
    card.append(choose)
    selected = text(Gtk, "尚未选择文件", True, 64)
    card.append(selected)
    status = text(Gtk, "请选择一个本机文件。")
    card.append(status)
    confirm_area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, visible=False)
    detail = text(Gtk, "")
    confirm_area.append(detail)
    row = Gtk.Box(spacing=8)
    approve = button(Gtk, "仅此次读取", primary=True)
    reject = button(Gtk, "取消授权")
    row.append(approve); row.append(reject)
    confirm_area.append(row); card.append(confirm_area)
    section_model = Gtk.StringList.new([])
    sections = Gtk.DropDown(model=section_model, hexpand=True)
    sections.update_property([Gtk.AccessibleProperty.LABEL], ["文档章节"])
    read_section = button(Gtk, "选择章节并确认读取")
    section_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, visible=False)
    section_box.append(sections); section_box.append(read_section); card.append(section_box)
    buf = Gtk.TextBuffer()
    sw, tv = app._make_scrolled_textview(buf, editable=False, min_height=160)
    tv.update_property([Gtk.AccessibleProperty.LABEL], ["本地文档正文预览"])
    sw.set_visible(False); card.append(sw)
    clear = button(Gtk, "清空预览并结束")
    clear.set_sensitive(False); card.append(clear)
    page.append(card)
    state = {"path": None, "token": None, "section": None, "headings": [],
             "phase": "idle", "generation": 0, "chooser": None}

    def discard(token, done=None):
        if not isinstance(token, str) or not token:
            return
        def erase():
            try:
                r = _unwrap(ui("inspect_selected_document_local", {"token": token, "confirmed": False}, timeout=5))
                ack = r.get("status") in {"cancelled", "expired_or_used"}
            except Exception:
                ack = False
            if done is not None:
                GLib.idle_add(done, ack)
        threading.Thread(target=erase, daemon=True).start()

    def update_buttons():
        phase = state["phase"]
        choose.set_sensitive(phase in {"idle", "displayed"})
        clear.set_sensitive(phase != "idle" or state["path"] is not None)
        confirm_area.set_visible(phase == "reviewing")
        approve.set_sensitive(phase == "reviewing")
        reject.set_sensitive(phase == "reviewing")
        section_box.set_visible(phase == "displayed" and bool(state["headings"]))
        read_section.set_sensitive(phase == "displayed" and bool(state["headings"]))

    def reset(message="已结束本次本地阅读。"):
        state["generation"] += 1
        token = state["token"]
        state.update(path=None, token=None, section=None, headings=[], phase="idle")
        generation = state["generation"]
        if token is not None:
            def receipt(ack):
                if generation == state["generation"]:
                    status.set_text(message + (" 核心已确认票据失效。" if ack else " 未收到撤销回执；未发送读取确认，票据将自动失效。"))
                return False
            discard(token, receipt)
        buf.set_text(""); sw.set_visible(False)
        section_model.splice(0, section_model.get_n_items(), [])
        selected.set_text("尚未选择文件")
        detail.set_text("")
        status.set_text(message)
        update_buttons()

    def start_worker(method, params, on_result):
        generation = state["generation"]
        def work():
            try:
                result = _unwrap(ui(method, params, timeout=10))
            except Exception:
                result = {}
            def finished():
                if generation != state["generation"]:
                    if method == "prepare_selected_document_local":
                        discard(result.get("token"))
                    return False
                on_result(result)
                return False
            GLib.idle_add(finished)
        threading.Thread(target=work, daemon=True).start()

    def prepare(path, section=None):
        if state["phase"] not in {"idle", "displayed"}:
            return
        if not isinstance(path, str) or not path.startswith("/") or Path(path).suffix.lower() not in {".txt", ".md", ".docx"}:
            reset("仅可选择本机 TXT、Markdown 或 DOCX 文件；未读取正文。")
            return
        state["generation"] += 1
        discard(state["token"])
        state.update(path=path, token=None, section=section, phase="preparing")
        # Clear all previous rendered bytes before authorizing another request.
        buf.set_text(""); sw.set_visible(False)
        selected.set_text(reviewed_text(path))
        status.set_text("正在核对所选文件信息，尚未读取正文…")
        update_buttons()
        def ready(data):
            token = data.get("token")
            size = data.get("size_bytes")
            name = data.get("name")
            if (data.get("ok") is not True or not isinstance(token, str) or not token
                    or not isinstance(size, int) or size < 0 or not isinstance(name, str)):
                discard(token)
                reset("未取得本次阅读许可：文件不可用、格式不支持或不满足本地安全条件。未确认读取。")
                return
            state.update(token=token, phase="reviewing")
            detail.set_text(f"文件：{reviewed_text(name)}\n大小：{size} 字节" +
                            (f"\n章节：{reviewed_text(section)}" if section else "\n内容：有限正文与章节列表") +
                            "\n是否允许此次本机读取？")
            status.set_text("请确认，或取消本次授权。")
            update_buttons()
        start_worker("prepare_selected_document_local", {"path": path}, ready)

    def selecting(_):
        if state["chooser"] is not None or state["phase"] not in {"idle", "displayed"}:
            return
        chooser = Gtk.FileChooserNative.new("选择一个本地文档", card.get_root(), Gtk.FileChooserAction.OPEN, "选择", "取消")
        chooser.set_select_multiple(False)
        filt = Gtk.FileFilter()
        filt.set_name("TXT、Markdown、DOCX")
        for suffix in ("txt", "md", "docx"):
            filt.add_suffix(suffix)
        chooser.add_filter(filt)
        state["chooser"] = chooser
        def response(dialog, code):
            state["chooser"] = None
            if code == Gtk.ResponseType.ACCEPT:
                item = dialog.get_file()
                prepare(item.get_path() if item else None)
            dialog.destroy()
        chooser.connect("response", response); chooser.show()

    def confirm(_):
        if state["phase"] != "reviewing" or not state["token"]:
            return
        params = {"token": state["token"], "confirmed": True}
        if state["section"] is not None:
            params["section"] = state["section"]
        state.update(token=None, phase="reading")
        status.set_text("已确认，本次本机读取正在进行…")
        update_buttons()
        def received(data):
            preview, headings = data.get("preview"), data.get("sections")
            if data.get("ok") is not True or not isinstance(preview, str) or not isinstance(headings, list):
                reset("本次本机读取未成功；可能是文件已变化、许可失效或格式处理失败。请重新选择。")
                return
            # Render as plain text; no HTML/Markdown execution, links, logs or auto-export.
            buf.set_text(preview); sw.set_visible(True)
            state.update(headings=[s for s in headings if isinstance(s, str) and s][:200], phase="displayed")
            section_model.splice(0, section_model.get_n_items(), state["headings"])
            if state["headings"]:
                sections.set_selected(0)
            status.set_text("此次授权已结束；仅显示本机结果。" + (" 正文已截断。" if data.get("truncated") is True else ""))
            update_buttons()
        start_worker("inspect_selected_document_local", params, received)

    def section_read(_):
        i = sections.get_selected()
        if state["phase"] == "displayed" and 0 <= i < len(state["headings"]):
            prepare(state["path"], state["headings"][i])

    choose.connect("clicked", selecting)
    read_section.connect("clicked", section_read)
    approve.connect("clicked", confirm)
    reject.connect("clicked", lambda *_: reset("已取消本次授权；未确认读取。"))
    clear.connect("clicked", lambda *_: reset("预览已清空，未发送新的读取确认。"))
    def detached(*_):
        chooser = state["chooser"]
        state["chooser"] = None
        if chooser is not None:
            chooser.destroy()
        reset()
    card.connect("unrealize", detached)
    update_buttons()
    # Native UI tests supply the synthetic file selection to the same callback;
    # all consent/reject/read operations use the actual GTK controls.
    card._document_controls = dict(state=state, select_path=prepare, choose=choose, approve=approve,
        reject=reject, clear=clear, sections=sections, read_section=read_section, status=status,
        preview=buf, confirm_area=confirm_area, preview_window=sw)
    return card
