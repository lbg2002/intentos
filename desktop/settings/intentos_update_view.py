"""Native, on-demand update controls. Network/verification policy lives in intentos_update."""
from pathlib import Path
import threading
import time

RELEASE_PAGE = "https://github.com/lbg2002/intentos/releases"


def build_update_page(app, Gtk, Gio, GLib, backend=None):
    scroll, page = app._make_scrolled_page("关于与更新", "IntentOS · 本机智能工作空间")

    # Hero Identity Card (Apple System Settings About style)
    card = app._make_card("当前安装")
    hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    hero.add_css_class("intentos-about-hero")
    ring_path = Path(__file__).resolve().parents[1] / "gtk-fallback" / "quick-chat-ring.svg"
    if ring_path.is_file():
        ring = Gtk.Image.new_from_file(str(ring_path))
        ring.set_pixel_size(48)
        ring.set_valign(Gtk.Align.CENTER)
        hero.append(ring)
    info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    info_col.set_valign(Gtk.Align.CENTER)
    brand = Gtk.Label(label="IntentOS", xalign=0)
    brand.add_css_class("intentos-nav-brand")
    version = Gtk.Label(label="读取本机版本…", xalign=0, wrap=True)
    version.add_css_class("intentos-version-label")
    channel = Gtk.Label(label="正在识别安装方式", xalign=0, wrap=True)
    channel.add_css_class("intentos-badge-source")
    channel.set_halign(Gtk.Align.START)
    info_col.append(brand)
    info_col.append(version)
    info_col.append(channel)
    hero.append(info_col)
    card.append(hero)
    page.append(card)

    # Software Update Card
    release = app._make_card("软件更新")
    status = Gtk.Label(label="尚未检查更新。", xalign=0, wrap=True)
    status.add_css_class("intentos-update-status")
    release.append(status)
    detail = Gtk.Label(label="有新版本时，你可以先查看本次更新内容。", xalign=0, wrap=True)
    detail.add_css_class("intentos-muted-lbl")
    release.append(detail)
    progressbar = Gtk.ProgressBar(show_text=True, visible=False)
    progressbar.add_css_class("intentos-update-progress")
    release.append(progressbar)

    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    check = Gtk.Button(label="检查更新")
    check.add_css_class("intentos-primary-btn")
    cancel_btn = Gtk.Button(label="取消", visible=False)
    release_link = Gtk.Button(label="查看官方发行页")
    release_link.add_css_class("intentos-ghost-btn")
    for button in (check, cancel_btn, release_link):
        actions.append(button)
    release.append(actions)

    page.append(release)

    dialog = Gtk.Window(title="软件更新", transient_for=app.win, modal=True,
                        hide_on_close=True, destroy_with_parent=True)
    dialog.set_default_size(440, 360)
    sheet = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16,
                    margin_top=24, margin_bottom=22, margin_start=24, margin_end=24)
    heading = Gtk.Label(xalign=0, wrap=True)
    heading.add_css_class("intentos-nav-brand")
    sheet.append(heading)
    notes = Gtk.ScrolledWindow(vexpand=True, min_content_height=125)
    notes.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    body = Gtk.Label(xalign=0, yalign=0, wrap=True, selectable=True, max_width_chars=46)
    notes.set_child(body)
    sheet.append(notes)
    hint = Gtk.Label(xalign=0, wrap=True)
    hint.add_css_class("intentos-muted-lbl")
    sheet.append(hint)
    actions_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, halign=Gtk.Align.END)
    dismiss = Gtk.Button(label="稍后")
    confirm = Gtk.Button(label="确定更新")
    confirm.add_css_class("intentos-primary-btn")
    actions_row.append(dismiss)
    actions_row.append(confirm)
    sheet.append(actions_row)
    dialog.set_child(sheet)

    state = {"installed": None, "checked": None, "updating": False, "job": None, "alive": True, "read": False}
    # Kept for focused GTK regression tests, not shared across windows or sessions.
    page._update_controls = dict(
        version=version,
        channel=channel,
        status=status,
        detail=detail,
        check=check,
        cancel=cancel_btn,
        confirm=confirm,
        dismiss=dismiss,
        confirm_box=dialog,
        body=body,
        progress=progressbar,
        state=state,
    )

    def module():
        if backend is not None:
            return backend
        import intentos_update
        return intentos_update

    def run(work, done, label="", *, updating=False):
        if state["job"] is not None:
            return
        event = threading.Event()
        state["job"] = event
        check.set_sensitive(False)
        state["updating"] = updating
        cancel_btn.set_visible(bool(label))
        cancel_btn.set_sensitive(True)
        dialog.hide()
        if label:
            status.set_text(label)

        def finish(value, error):
            if state["job"] is not event or not state["alive"]:
                return False
            state["job"] = None
            state["updating"] = False
            check.set_sensitive(True)
            cancel_btn.set_visible(False)
            if event.is_set():
                status.set_text("已取消。")
                detail.set_text("未安装更新。")
                progressbar.set_visible(False)
                state["checked"] = None
            elif error:
                status.set_text("操作未完成。")
                detail.set_text(error)
                state["checked"] = None
                progressbar.set_visible(False)
            else:
                done(value)
            return False

        def worker():
            try:
                value, error = work(event), None
            except Exception as exc:
                # Backend error messages are bounded and rendered as text.
                value, error = None, str(exc)[:500] or type(exc).__name__
            if updating and not state["alive"]:
                import subprocess
                try:
                    subprocess.run(["/usr/bin/notify-send", "IntentOS", error or f"已更新至 {value}"],
                                   timeout=5, check=False)
                except (OSError, subprocess.SubprocessError):
                    pass
            GLib.idle_add(finish, value, error)

        threading.Thread(target=worker, daemon=not updating).start()

    def install_info(info):
        state["installed"] = info
        version.set_text("v" + str(info["version"]).lstrip("v") if info.get("version") else "版本未确认")
        channel.set_text(str(info.get("display") or "安装方式未确认")[:160])

    def read_metadata(*_):
        if state["read"] or app.smoke_mode:
            return
        state["read"] = True
        run(lambda _: module().installed_state(), install_info)

    def checked(info):
        state["checked"] = info
        release_status = {
            "current": "没有更高的正式版",
            "available": "发现新版本",
            "unversioned": "当前版本无法比较",
            "unavailable": "暂无法完成更新检查",
        }
        status.set_text(release_status.get(info.get("status"), "更新状态未确认"))
        detail.set_text(str(info.get("message") or "请查看发行页。")[:500])
        if info.get("status") == "available":
            status.set_text("新版本 " + str(info.get("version") or "待确认"))
            if info.get("asset"):
                heading.set_text(f"IntentOS {info['version']} · 本次更新")
                body.set_text(info.get("notes") or "此版本未提供更新说明。")
                notes.get_vadjustment().set_value(0)
                hint.set_text("将在后台下载并安装。" + ("系统可能会请求授权。" if info["asset"].endswith(".deb") else "下次启动时生效。"))
                dialog.present()
                dismiss.grab_focus()

    def request_check(*_):
        state["checked"] = None
        progressbar.set_visible(False)

        def work(event):
            info = module().installed_state()
            result = module().check_update(installed=info, cancel=event)
            return info, result

        def done(pair):
            install_info(pair[0])
            checked(pair[1])

        run(work, done, "正在检查正式发行版…")

    def begin_download(*_):
        info = state["checked"]
        if not dialog.get_visible() or not info or info.get("status") != "available" or not info.get("asset"):
            return
        progressbar.set_visible(True)
        progressbar.set_fraction(0)
        progressbar.set_text("等待下载")
        last = 0.0

        def work(event):
            def progress(received, total):
                nonlocal last
                now = time.monotonic()
                if now - last < 0.15 and received != total:
                    return
                last = now

                def show():
                    if not state["alive"] or state["job"] is not event:
                        return False
                    if total and total > 0:
                        progressbar.set_fraction(max(0, min(1, received / total)))
                        progressbar.set_text(f"{received/1048576:.1f} / {total/1048576:.1f} MiB")
                    else:
                        progressbar.set_text(f"已下载 {received/1048576:.1f} MiB")
                    return False

                GLib.idle_add(show)

            path = module().download_update(info, cancel=event, progress=progress)
            # Cancellation is available during transfer only.
            with phase_lock:
                if event.is_set():
                    return None
                installing.set()

            def show_install():
                if state["alive"] and state["job"] is event:
                    cancel_btn.set_visible(False)
                    progressbar.set_text("完整性校验已通过")
                    status.set_text("正在安装更新…")
                return False

            GLib.idle_add(show_install)
            return module().install_update(info, path)

        def done(version):
            state["checked"] = None
            progressbar.set_visible(False)
            status.set_text(f"已更新至 {version}")
            detail.set_text("下次启动时使用新版本。当前任务和服务不会被强制重启。")
            check.set_sensitive(False)

        installing.clear()
        detail.set_text("可以关闭设置，更新将在后台继续。")
        run(work, done, "正在下载并校验…", updating=True)

    phase_lock = threading.Lock()
    installing = threading.Event()

    def cancel(*_):
        event = state["job"]
        with phase_lock:
            if event and not installing.is_set():
                event.set()
                cancel_btn.set_sensitive(False)
                status.set_text("正在取消…")

    def open_release(*_):
        try:
            Gio.AppInfo.launch_default_for_uri(RELEASE_PAGE, None)
        except Exception:
            detail.set_text("请在浏览器访问 " + RELEASE_PAGE)

    def on_close(*_):
        state["alive"] = False
        dialog.destroy()
        if state["job"] and not state["updating"]:
            state["job"].set()
        return False

    # Closing settings only cancels an unconfirmed check.
    app.win.connect("close-request", on_close)
    app._dispose_update_page = on_close
    check.connect("clicked", request_check)
    confirm.connect("clicked", begin_download)
    dismiss.connect("clicked", lambda *_: dialog.hide())
    cancel_btn.connect("clicked", cancel)
    release_link.connect("clicked", open_release)
    scroll.connect("map", read_metadata)
    return scroll
