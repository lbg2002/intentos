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
    detail = Gtk.Label(label="仅检查项目的正式发行版。不自动下载、安装或重启。", xalign=0, wrap=True)
    detail.add_css_class("intentos-muted-lbl")
    release.append(detail)
    progressbar = Gtk.ProgressBar(show_text=True, visible=False)
    progressbar.add_css_class("intentos-update-progress")
    release.append(progressbar)

    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    check = Gtk.Button(label="检查更新")
    check.add_css_class("intentos-primary-btn")
    download = Gtk.Button(label="下载并校验", sensitive=False)
    cancel_btn = Gtk.Button(label="取消", visible=False)
    release_link = Gtk.Button(label="查看官方发行页")
    release_link.add_css_class("intentos-ghost-btn")
    for button in (check, download, cancel_btn, release_link):
        actions.append(button)
    release.append(actions)

    confirm_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
    confirm_box.add_css_class("intentos-update-confirm")
    body = Gtk.Label(label="", xalign=0, wrap=True)
    confirm_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    confirm = Gtk.Button(label="确认下载")
    confirm.add_css_class("intentos-primary-btn")
    dismiss = Gtk.Button(label="返回")
    confirm_actions.append(confirm)
    confirm_actions.append(dismiss)
    confirm_box.append(body)
    confirm_box.append(confirm_actions)
    release.append(confirm_box)

    locate = Gtk.Button(label="打开已校验文件所在目录", visible=False, halign=Gtk.Align.START)
    release.append(locate)
    page.append(release)

    # Safety Guarantee Card
    safe = app._make_card("更新保障")
    safe_note = Gtk.Label(
        label="拒绝旧版本及未通过完整性校验的下载。安装需要你自行确认；先保存草稿、完成当前任务与待审批操作，退出程序后再安装。你的会话、权限和设置不会由此页面修改。",
        wrap=True,
        xalign=0,
    )
    safe_note.add_css_class("intentos-muted-lbl")
    safe.append(safe_note)
    page.append(safe)

    state = {"installed": None, "checked": None, "file": None, "job": None, "alive": True, "read": False}
    # Kept for focused GTK regression tests, not shared across windows or sessions.
    page._update_controls = dict(
        version=version,
        channel=channel,
        status=status,
        detail=detail,
        check=check,
        download=download,
        cancel=cancel_btn,
        confirm=confirm,
        dismiss=dismiss,
        confirm_box=confirm_box,
        locate=locate,
        progress=progressbar,
        state=state,
    )

    def module():
        if backend is not None:
            return backend
        import intentos_update
        return intentos_update

    def run(work, done, label=""):
        if state["job"] is not None:
            return
        event = threading.Event()
        state["job"] = event
        check.set_sensitive(False)
        download.set_sensitive(False)
        cancel_btn.set_visible(bool(label))
        cancel_btn.set_sensitive(True)
        confirm_box.set_visible(False)
        if label:
            status.set_text(label)

        def finish(value, error):
            if state["job"] is not event or not state["alive"]:
                return False
            state["job"] = None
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
            GLib.idle_add(finish, value, error)

        threading.Thread(target=worker, daemon=True).start()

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
            download.set_sensitive(bool(info.get("asset")))

    def request_check(*_):
        state["checked"] = None
        state["file"] = None
        locate.set_visible(False)
        progressbar.set_visible(False)

        def work(event):
            info = module().installed_state()
            result = module().check_update(installed=info, cancel=event)
            return info, result

        def done(pair):
            install_info(pair[0])
            checked(pair[1])

        run(work, done, "正在检查正式发行版…")

    def ask_download(*_):
        info = state["checked"]
        if not info or info.get("status") != "available" or not info.get("asset") or state["job"] is not None:
            return
        body.set_text("下载 " + str(info.get("version") or "") + " 的官方发行文件并校验？不会自动执行或安装下载内容。")
        confirm_box.set_visible(True)
        confirm.grab_focus()

    def begin_download(*_):
        info = state["checked"]
        if not confirm_box.get_visible() or not info or info.get("status") != "available" or not info.get("asset"):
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

            return module().download_update(info, cancel=event, progress=progress)

        def done(path):
            state["file"] = Path(path)
            progressbar.set_fraction(1)
            progressbar.set_text("完整性校验已通过")
            status.set_text("文件已下载并校验")
            if str(info.get("asset", "")).endswith(".deb"):
                guide = "打开下载目录，使用系统软件安装器安装 DEB。"
            else:
                guide = "打开下载目录，按照官方发行页的用户级安装说明操作；本页面不会解压或运行安装脚本。"
            detail.set_text("尚未安装。请先结束任务与待审批，退出程序后再" + guide)
            locate.set_visible(True)

        run(work, done, "正在下载并校验…")

    def cancel(*_):
        event = state["job"]
        if event:
            event.set()
            cancel_btn.set_sensitive(False)
            status.set_text("正在取消…")

    def open_location(*_):
        path = state["file"]
        if path is None:
            return
        try:
            Gio.AppInfo.launch_default_for_uri(path.parent.absolute().as_uri(), None)
        except Exception:
            detail.set_text("无法打开目录：" + str(path.parent))

    def open_release(*_):
        try:
            Gio.AppInfo.launch_default_for_uri(RELEASE_PAGE, None)
        except Exception:
            detail.set_text("请在浏览器访问 " + RELEASE_PAGE)

    def on_close(*_):
        state["alive"] = False
        if state["job"]:
            state["job"].set()
        return False

    # Cancel work on destruction, not on temporary page navigation.
    app.win.connect("close-request", on_close)
    app._dispose_update_page = on_close
    check.connect("clicked", request_check)
    download.connect("clicked", ask_download)
    confirm.connect("clicked", begin_download)
    dismiss.connect("clicked", lambda *_: confirm_box.set_visible(False))
    cancel_btn.connect("clicked", cancel)
    release_link.connect("clicked", open_release)
    locate.connect("clicked", open_location)
    scroll.connect("map", read_metadata)
    return scroll
