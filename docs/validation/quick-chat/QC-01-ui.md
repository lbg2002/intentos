# QC-01 · GTK 唤起（候选，不更改默认）
基线 9d7ea82。独立 Gtk.Application 转交 --show/--toggle、临时布局选项、显式剪贴板或仅填入草稿。不通过总线广播草稿；临时数据仅存在私有运行时目录、一次读取，不是模型输入。重复 show 不强夺焦点，收起保留唯一窗口。首帧不再等待 gsettings 子进程，不主动探测远端模型、记忆、语音。新模式收起不终止任务，经典模式保留忙时 Esc；Ctrl+. 仅向回合控制器请求取消。键绑定脚本必须由用户显式启动，默认从不写系统设置。
- L1：/usr/bin/python3 scripts/test-quick-chat-activation.py（3/3），python3 scripts/test-audit-native.py（GTK 与 GNOME 各 4 场景），语法通过。快捷键测试为内存 GSettings（非桌面注册/按键证据）。
- 未验：真实 Fcitx、物理长按/锁屏、注销重登、100 对热键，分别要求 Ubuntu GNOME Wayland 真机。
- 回退：quick_chat_shortcut.py disable 只清理随问自有绑定。原 GTK/扩展/Web/CLI 仍在。不启用新布局或停用扩展作为安装副作用。
