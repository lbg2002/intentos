# QC-02 显示偏好 · 2026-12-25

基线 `9d7ea82`。状态 **implemented_unverified**（L1 与隔离 GNOME 实例通过，未更改或验收用户桌面）。按旧字段浮动/工作区 + nullable 新布局覆盖处理，不把 workspace 当成全屏。未知新模式在读取时保留；缺/旧 daemon 不假报保存。恢复“原有方式”只清除布局覆盖，不重置主题、缩放、快捷键或其他偏好。

- 代码：`config_center/{schema,store,mod}.rs`、`desktop/settings/intentos-settings.py`、`scripts/test-quick-chat-settings.py`。
- 保留原有 11 页、参数、命令与旧扩展；增加“随问 · 显示与唤起”（`intentos-settings --page interaction`）。同一设置应用冷/热启动均路由，独立从圆环打开时不等待全套模型和个人数据查询。试用/结束试用请求独立 GTK 客户端临时切换，不写配置。原生设置普通的下拉框可键盘操作，未做四张独立小预览图。
- 修改三个键前重新读取当前值、逐字段检查冲突、局部写入并精确读回。未知字段旧 daemon 不会被写入。用户主动选择快捷键检查、启用及撤回通过 QC-01 快捷键工具，不替换用户已有绑定。显示方式/唤起途径互不修改。
- L1：`python3 scripts/test-quick-chat-settings.py` 7/7。后端 `cargo test --locked -p intentosd --lib quick_chat_display_patch_preserves_legacy_and_rejects_stale_edits` 1/1 通过；用合成工作区真实落盘与重新加载，覆盖四种模式、清除、旧字段、错误参数和过期窗口。lbg 缺 SQLite 开发链接文件，使用仅临时目录的本机运行库链接，没有安装系统包。
- 原生隔离显示：GNOME Shell 无头 Wayland/私有 D-Bus、临时 HOME/XDG，1040×760。在原生 GTK4 上 `--smoke-ui` 实例化 12 页、CSS 错误 0、PyGI 警告 0。实际运行 `--page interaction`，随后 `--page quick-chat`，第二个调用返回、首个实例仍持有 D-Bus 名称。没有操作现有日常桌面。
- 未证：用户 GNOME 的热键冲突/真实按键、读屏、Fcitx、混合缩放以及 Q06 48 种切换情景，不据本包结果启用新默认。纹理/动效仅保存偏好，具体桌面支持由 QC-06/09 的渲染能力决定。
