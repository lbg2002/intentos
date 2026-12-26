#!/usr/bin/env python3
"""Real GTK4 Wayland showcase capture for IntentOS × 随问 redesign.
Renders actual GTK4 widgets via Gtk.WidgetPaintable + Gtk.Snapshot inside an
isolated headless GNOME 50.1 Wayland session. Zero HTML mockups, zero desktop
screen capture, zero access to real user files/history/credentials.
"""
from pathlib import Path
import os
import runpy
import sys
import time

if os.environ.get("QC_ISOLATED_DESKTOP") != "1" or not os.environ.get("INTENTOS_BASE_DIR") or not os.environ.get("QC_SHOTS"):
    sys.exit("Requires isolated Wayland desktop, empty HOME, INTENTOS_BASE_DIR and QC_SHOTS.")

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ["QC_SHOTS"])
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "desktop/gtk-fallback"))
sys.path.insert(0, str(ROOT / "desktop/settings"))

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk
from quick_chat_search import Catalog

try:
    from PIL import Image
except ImportError:
    Image = None


def settle(duration=0.14):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + duration
    while time.monotonic() < end:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.005)


def snap_window(win, out_path):
    settle(0.16)
    p = Gtk.WidgetPaintable.new(win)
    snap = Gtk.Snapshot.new()
    w, h = win.get_width(), win.get_height()
    if w <= 0 or h <= 0:
        raise ValueError(f"invalid window size {w}x{h} for {out_path}")
    p.snapshot(snap, w, h)
    node = snap.to_node()
    if node is None:
        raise ValueError(f"empty GTK snapshot for {out_path}")
    tex = win.get_renderer().render_texture(node)
    tex.save_to_png(str(out_path))
    return w, h


def build_catalog():
    # Use real installed desktop IDs ONLY for native GIcon lookup demonstration;
    # no launch RPC is ever invoked.
    candidates = [
        ("org.gnome.Nautilus.desktop", "文件", "系统", "wenjian", "wj", "Files"),
        ("org.gnome.Terminal.desktop", "终端", "系统", "zhongduan", "zd", "Terminal"),
        ("org.gnome.TextEditor.desktop", "文本编辑器", "系统", "wenbenbianjiqi", "wbbjq", "Text Editor"),
        ("org.gnome.Calculator.desktop", "计算器", "系统", "jisuanqi", "jsq", "Calculator"),
        ("org.gnome.Settings.desktop", "设置", "系统", "shezhi", "sz", "Settings"),
        ("firefox_firefox.desktop", "Firefox 浏览器", "Snap · 系统默认浏览器", "liulanqi", "llq", "Browser"),
        ("code.desktop", "Visual Studio Code", "系统", "vscode", "vsc", "Code"),
        ("org.gnome.Ptyxis.desktop", "终端", "系统", "zhongduan", "zd", "Terminal"),
    ]
    apps = []
    for did, name, src, pf, pi, alias in candidates:
        apps.append({
            "desktop_id": did,
            "name": name,
            "source": src,
            "pinyin_full": pf,
            "pinyin_init": pi,
            "aliases": [alias],
        })
    return Catalog({"epoch": "showcase-v1", "valid_ms": 120000, "apps": apps}, default_browser="firefox_firefox.desktop")


def capture_launcher():
    src = runpy.run_path(str(ROOT / "desktop/gtk-fallback/intentos-launcher.py"), run_name="qc_redesign_shot")
    demo_frames = []

    def draw(app, win):
        assert not app.css_errors, f"CSS errors: {app.css_errors}"
        ui = app.quick_surface
        ui.catalog = build_catalog()
        ui.loaded = time.monotonic()
        # Prevent background catalog fetch during deterministic offline capture.
        ui.rpc = lambda *a, **k: {"ok": False}

        def shot(name):
            w, h = snap_window(win, OUT / f"{name}.png")
            print(f"[shot] {name}.png ({w}x{h})")

        def add_demo(name, ms):
            p = OUT / f"_frame_{len(demo_frames):02d}_{name}.png"
            snap_window(win, p)
            demo_frames.append((p, ms))

        win.present()

        # 1. Empty floating pill (Dark & Light)
        for theme in ("dark", "light"):
            app._apply_theme(theme == "light")
            ui.apply("launcher")
            app._clear_box(app.chat_stream)
            app._render_welcome_state()
            app._set_input_text("")
            ui.sync_shape()
            shot(f"launcher-empty-{theme}")
        app._apply_theme(False)
        add_demo("empty", 950)

        # 2. App Search Spotlight with native GIcon & selection (Dark & Light)
        app._set_input_text("终端")
        settle(0.12)
        add_demo("search_unselected", 550)
        ui.key(Gdk.KEY_Down)
        settle(0.10)
        for theme in ("dark", "light"):
            app._apply_theme(theme == "light")
            shot(f"launcher-search-{theme}")
        app._apply_theme(False)
        add_demo("search_selected", 950)

        # 3. Safe Arithmetic Calculator Preview
        app._set_input_text("128 × 36")
        settle(0.12)
        shot("launcher-calc-dark")
        add_demo("calc", 900)

        # 4. Streaming preview -> Short Answer (Dark & Light)
        app._set_input_text("")
        app._append_user_bubble("怎么把两张照片并排比较？", False)
        ph = app._append_thinking_placeholder()
        app._set_busy_state(True)
        ui.sync_shape()
        ph._thinking_lbl.set_text("在图库中选中两张照片，")
        add_demo("stream_1", 320)
        ph._thinking_lbl.set_text("在图库中选中两张照片，再打开「对比」视图。")
        add_demo("stream_2", 340)
        app.chat_stream.remove(ph)
        app._set_busy_state(False)
        app._append_assistant_turn(
            {
                "ok": True,
                "backend_used": "zcode",
                "model_used": "gpt-5.4",
                "reply_markdown": "在图库中选中两张照片，再打开 **对比**。\n\n放大其中一张查看细节；开启联动缩放时，两边会保持相同的观察位置。",
            },
            "怎么把两张照片并排比较？",
        )
        ui.sync_shape()
        for theme in ("dark", "light"):
            app._apply_theme(theme == "light")
            shot(f"launcher-short-answer-{theme}")
        app._apply_theme(False)
        add_demo("short_answer", 1100)

        # 5. Long-form Reading with Markdown + Code Block + Scroll & Jump-to-Latest
        app._clear_box(app.chat_stream)
        app._append_user_bubble("写一段 Python 示例，用 asyncio 并发请求两个本地健康检查接口，并给出超时保护。", False)
        long_md = (
            "## 并发健康检查方案\n\n"
            "使用 `asyncio.gather` 配合 `asyncio.wait_for` 可以同时检查多个本地端点，并在单点卡死时及时失败：\n\n"
            "- **独立超时**：每个请求单独限制 `1.5s`，避免慢服务拖垮整体响应。\n"
            "- **异常隔离**：设置 `return_exceptions=True` 保留已成功端点的状态。\n"
            "- **零阻塞主线程**：适用于桌面客户端或守护进程探活。\n\n"
            "```python\n"
            "import asyncio\n\n"
            "async def probe(name: str, delay: float) -> dict:\n"
            "    try:\n"
            "        await asyncio.wait_for(asyncio.sleep(delay), timeout=1.5)\n"
            "        return {'service': name, 'ok': True}\n"
            "    except asyncio.TimeoutError:\n"
            "        return {'service': name, 'ok': False, 'error': 'timeout'}\n\n"
            "async def main() -> list[dict]:\n"
            "    return await asyncio.gather(\n"
            "        probe('intentosd', 0.08),\n"
            "        probe('indexer', 0.14),\n"
            "        return_exceptions=True,\n"
            "    )\n"
            "```\n\n"
            "### 补充建议\n\n"
            "在 GNOME Wayland 桌面客户端中，应将后台探测结果通过 `GLib.idle_add` 回传主线程，避免直接从工作线程操作 GTK 控件。\n\n"
            "同时建议为高频状态查询添加**退避策略**（如空返回时 `60ms → 120ms → 240ms → 1000ms`），保证空闲时接近零 CPU 占用。"
        )
        app._append_assistant_turn(
            {
                "ok": True,
                "backend_used": "codex",
                "model_used": "gpt-5.4",
                "reply_markdown": long_md,
                "trace_dots": [
                    {"kind": "thinking", "color": "gray", "title": "分析需求", "detail": "并发健康检查与超时隔离"},
                    {"kind": "tool_ok", "color": "green", "title": "生成代码示例", "detail": "Python 3.12+ asyncio"},
                ],
                "context_compression": {"enabled": True, "included_qa_turns": 2, "compressed_estimated_tokens": 412, "saved_pct": 42.0},
            },
            "写一段 Python 示例，用 asyncio 并发请求两个本地健康检查接口，并给出超时保护。",
        )
        ui.sync_shape()
        settle(0.18)
        adj = app.chat_scroll.get_vadjustment()
        adj.set_value(0)
        settle(0.12)
        for theme in ("dark", "light"):
            app._apply_theme(theme == "light")
            shot(f"launcher-long-reading-{theme}")
        app._apply_theme(False)
        add_demo("long_reading", 1100)

        # 6. Inline Approval Card (Dark & Light)
        app._clear_box(app.chat_stream)
        app._append_user_bubble("查找 ~/Documents 下的项目验收报告", False)
        app._append_assistant_turn(
            {
                "ok": True,
                "session_id": "ses_demo_ap",
                "backend_used": "zcode",
                "model_used": "gpt-5.4",
                "reply_markdown": "检索受保护目录需要你的明确确认：",
                "trace_dots": [
                    {"kind": "approval", "color": "amber", "title": "等待人工审批: file.search", "detail": "~/Documents"},
                ],
                "pending_approval": {
                    "approval_id": "apr_demo_1",
                    "capability_id": "file.search",
                    "arguments": {"path": "~/Documents", "query": "验收报告"},
                    "summary": "检索个人文档目录（~/Documents），仅读取文件名与元数据",
                    "diff_preview": "风险等级: R2 敏感目录检索  ·  作用范围: ~/Documents (只读)",
                    "expires_at": "19:45:00",
                    "reversible": False,
                    "nonce": "demo",
                    "digest": "sha256:demo",
                },
            },
            "查找 ~/Documents 下的项目验收报告",
        )
        ui.sync_shape()
        for theme in ("dark", "light"):
            app._apply_theme(theme == "light")
            shot(f"launcher-approval-{theme}")
        app._apply_theme(False)
        add_demo("approval", 1200)

        # 7. Collapse back to pill with restore chip
        ui.collapse_to_pill()
        shot("launcher-collapsed-dark")
        add_demo("collapsed", 950)
        ui.restore_from_pill()

        # 8. Error Recovery Card
        app._clear_box(app.chat_stream)
        app._append_user_bubble("检查今天的工作计划", False)
        app._append_assistant_turn(
            {
                "ok": False,
                "backend_used": "offline",
                "model_used": "",
                "reply_markdown": "无法连接到 `intentosd` 守护进程，当前请求未发送。",
                "trace_dots": [
                    {"kind": "tool_err", "color": "red", "title": "守护进程未连接", "detail": "ui.sock unavailable"},
                ],
            },
            "检查今天的工作计划",
        )
        ui.sync_shape()
        shot("launcher-error-dark")

        # 9. Classic Empty Utility Window (Dark & Light)
        app._clear_box(app.chat_stream)
        app._set_status_dot("idle")
        app._render_welcome_state()
        ui.apply("classic")
        for theme in ("dark", "light"):
            app._apply_theme(theme == "light")
            shot(f"classic-empty-{theme}")

        # 10. Capsule Layout (Dark & Light)
        ui.apply("capsule")
        for theme in ("dark", "light"):
            app._apply_theme(theme == "light")
            shot(f"capsule-{theme}")

        # 11. Immersive Fullscreen (Empty Dark/Light + Reading Dark)
        ui.apply("immersive")
        for theme in ("dark", "light"):
            app._apply_theme(theme == "light")
            shot(f"immersive-empty-{theme}")
        app._apply_theme(False)
        app._append_user_bubble("为什么只测角也能完成航天器定轨？", False)
        app._append_assistant_turn(
            {
                "ok": True,
                "backend_used": "zcode",
                "model_used": "gpt-5.4",
                "reply_markdown": (
                    "## 仅测角定轨（Angles-Only Orbit Determination）核心原理\n\n"
                    "光学望远镜虽然不能直接测量距离，但每个观测时刻都会提供一条指向航天器的**视线方向向量**（赤经 α 与赤纬 δ）。\n\n"
                    "- **动力学约束**：航天器受中心引力场约束，必须满足二体运动方程（6 个独立轨道根数）。\n"
                    "- **观测方程数量**：3 个不同时刻的测角数据恰好提供 `3 × 2 = 6` 个独立标量观测，与待求状态维度匹配。\n"
                    "- **经典求解法**：Gauss 法、Laplace 法与 Double-R 迭代法均利用视线方向与测站位置矢量共同反演斜距。"
                ),
            },
            "为什么只测角也能完成航天器定轨？",
        )
        ui.sync_shape()
        shot("immersive-reading-dark")

        # Build genuine GTK4 animated GIF from sequential captures
        if Image is not None and demo_frames:
            canvas_w = max(Image.open(p).width for p, _ in demo_frames) + 48
            canvas_h = max(Image.open(p).height for p, _ in demo_frames) + 48
            pil_frames = []
            durations = []
            for p, ms in demo_frames:
                im = Image.open(p).convert("RGBA")
                bg = Image.new("RGBA", (canvas_w, canvas_h), (18, 21, 30, 255))
                x = (canvas_w - im.width) // 2
                y = (canvas_h - im.height) // 2
                bg.alpha_composite(im, (x, y))
                pil_frames.append(bg.convert("RGB").quantize(colors=256))
                durations.append(ms)
            gif_path = OUT / "transition-demo-dark.gif"
            pil_frames[0].save(
                gif_path,
                save_all=True,
                append_images=pil_frames[1:],
                duration=durations,
                loop=0,
                optimize=True,
            )
            print(f"[demo] {gif_path} ({len(pil_frames)} frames)")
            for p, _ in demo_frames:
                try:
                    p.unlink()
                except OSError:
                    pass
        return 0

    return src["run_gtk_app"](inspect_ui=draw)


def capture_settings():
    src = runpy.run_path(str(ROOT / "desktop/settings/intentos-settings.py"), run_name="qc_settings_shot")

    def draw(app, win, stack):
        assert not app.css_errors, f"Settings CSS errors: {app.css_errors}"
        win.present()
        stack.set_visible_child_name("interaction")
        settle(0.28)
        for theme in ("dark", "light"):
            app._apply_theme(theme == "light")
            w, h = snap_window(win, OUT / f"settings-interaction-{theme}.png")
            print(f"[shot] settings-interaction-{theme}.png ({w}x{h})")
        stack.set_visible_child_name("about")
        settle(0.28)
        app._apply_theme(False)
        w, h = snap_window(win, OUT / "settings-about-dark.png")
        print(f"[shot] settings-about-dark.png ({w}x{h})")
        app._apply_theme(True)
        w, h = snap_window(win, OUT / "settings-about-light.png")
        print(f"[shot] settings-about-light.png ({w}x{h})")
        return 0

    return src["run_settings_ui"](smoke_ui=True, inspect_ui=draw)


def capture_ring_compact():
    import types
    src = runpy.run_path(str(ROOT / "desktop/settings/intentos-settings.py"), run_name="qc_ring_shot")
    # Use the actual compact ring deep-link path (640x660) with smoke_mode to avoid live RPC
    app_cls_runner = src["run_settings_ui"]
    # Render compact window via inspect_ui isn't exposed for compact, so construct via build directly:
    from gi.repository import Gio
    win = Gtk.ApplicationWindow(title="随问 · 显示与唤起")
    win.set_default_size(640, 660)
    win.add_css_class("intentos-settings-win")
    provider = Gtk.CssProvider()
    provider.load_from_string(src["SETTINGS_CSS"])
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def _run_compact(app, w, stack):
        # Recreate compact view shell on a separate window for authentic 640x660 capture
        cw = Gtk.Window(title="随问 · 显示与唤起")
        cw.set_default_size(640, 660)
        cw.add_css_class("intentos-settings-win")
        app._compact = True
        app._compact_page = "interaction"
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        cstack = Gtk.Stack(vexpand=True)
        old_win = app.win
        app.win = cw
        app._build_interaction(cstack)
        cstack.set_visible_child_name("interaction")
        outer.append(cstack)
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("intentos-compact-footer")
        footer.append(Gtk.Label(label="IntentOS 设置中心", xalign=0, hexpand=True, css_classes=["intentos-muted-lbl"]))
        footer.append(Gtk.Button(label="所有设置"))
        outer.append(footer)
        cw.set_child(outer)
        cw.present()
        for theme in ("dark", "light"):
            if theme == "light":
                cw.add_css_class("intentos-light-theme")
            else:
                cw.remove_css_class("intentos-light-theme")
            app._apply_theme(theme == "light")
            ww, hh = snap_window(cw, OUT / f"settings-ring-{theme}.png")
            print(f"[shot] settings-ring-{theme}.png ({ww}x{hh})")
        app.win = old_win
        cw.destroy()
        return 0

    return app_cls_runner(smoke_ui=True, inspect_ui=_run_compact)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "launcher"
    if mode == "launcher":
        return capture_launcher()
    if mode == "settings":
        return capture_settings()
    if mode == "ring":
        return capture_ring_compact()
    sys.exit(f"unknown mode: {mode}")


if __name__ == "__main__":
    sys.exit(main())
