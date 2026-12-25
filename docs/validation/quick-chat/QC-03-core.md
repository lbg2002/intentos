# QC-03 · 受控桌面启动
标准 GTK 私有套接字增加 quick_chat_catalog / quick_chat_launch / quick_chat_launch_status。公开 D-Bus、Web 通用模块与模型工具均不提供该入口。复用既有应用 SQLite 索引、拼音/别名、Broker 和 app.launch 原策略；UI 只得到静态匹配字段，不收到文件路径或 Exec；没有逐键扫描/网络/模型开销。epoch 在内存中保持两分钟，最多 4096 条静态索引和 512 个收据，过时或重启拒绝旧请求。请求仅接受原目录中的精确 ID、快照与 UUID；文件身份改变、撤销安装或严格模式均不走旧模糊/回退通路。UI 以 GIO 成功仅标「请求已发、窗口待核验」，无自动重复执行。直接选择不会制造模型回合。

L1：Rust 三组（同一请求/错绑 ID、替换/移除/重启快照、拒绝额外路径/凭据/命令），均通过。L2/嵌套图形：lbg Ubuntu 26.04.1 GNOME 50.1，独立 HOME/XDG/D-Bus 与无扩展 headless Wayland 显示；合成 .desktop 调用真的 GTK4 应用，私有 RPC → Broker/Policy → GIO 受理并以窗口首帧回调独立检查；同一请求重试返回相同收据且只显示一帧通知；回查不再派发、卸载后禁止启动。复现脚本 scripts/qc-acceptance/desktop-launch.py（必须专用环境，拒绝在日常显示运行）。未在日常用户桌面启/停扩展，未认证 WPS/多显示器/IME/真实用户快捷键。原 SC 不升级，未作为新默认。

额外原生键盘链路：受控 Xvfb / D-Bus 内真实输入合成应用名（未启动），再 Down + Return 确认；完整 GTK → 私有 Rust 套接字 → Broker/Policy → GIO → 实际 GTK 窗口首帧，原入口已隐藏。不是物理 GNOME 快捷键或屏幕焦点认证。
