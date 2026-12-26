# QC-06 · 四种原生显示方式
旧 GTK、Web、CLI 和两个项目的传统 GNOME 入口均保留，不启用、不改绑。新模式仅试用或由本人设置。四者使用同一 GtkTextBuffer、会话、滚动容器与回合控制器；不会创建四个 UI 进程或重复订阅/执行。设置、剪贴板、语音、旧模型/记忆/权限工具均有入口。新模式不截屏、不铺全屏透明抓键层；玻璃为窗内高不透明度材质，后方桌面模糊未承诺。全屏仅本人显式选择。已知权限/无痕限制不能因换布局而解除。窗口消失不等于同意审批。

| 检查 | 环境与结果 |
|---|---|
| 四模式 12 个有向切换 × 草稿/生成/审批/上滚 | lbg GTK4，独立 Xvfb/X11：48/48；临时 GNOME Shell 50.1 Wayland（1280×800、800×1280 两块虚拟屏）：48/48；输入框、光标选区、合成附件引用、会话标识及审批卡继续使用原对象；没有派发动作 |
| 滚动、输入法、过期候选 | 上滚后不跳到底部，局部锚点按已读消息定位，最多两个帧回调；选区保护最多三帧，键鼠活动/收起即作废。模拟 preedit 阻止切换；核心租期过后只能刷新，显示旧行时点击也不会派发 |
| 实际画面两轮核查 | 私有 GNOME 场景，只读取**本应用自身** GTK 渲染树，对照深/浅 8 张 PNG。初轮发现退出全屏后胶囊留下大块空白、经典顶栏变宽；复核空白胶囊 418×78，输入条 680×78，经典 480×640、全屏 1280×800。经典低频按钮移入“更多经典工具”，未删除 |
| 安全和真实性 | 上述是隔离原生界面、合成回合/审批/数据，不是物理多屏、Fcitx、模型推理或真实审批/执行验收。bwrap 内试跑 GNOME 曾因只读 AppArmor 查询失败；改用清空继承环境、临时 HOME、私有 XDG/D-Bus（含 system bus 指向测试 bus）的 GNOME，无需改变用户桌面 |
| 尚未覆盖 | 实体双屏热插拔/分数缩放、实机快捷键注册/切焦、Orca、真实输入法候选、多任务/审批、真正模糊与跨扩展联动、物理功耗；这些均不能签署 L3/L4，保持旧默认 |

**复现**：新建隔离显示、总线与临时 HOME、INTENTOS_BASE_DIR；置 `QC_ISOLATED_DESKTOP=1` 后运行 `/usr/bin/python3 scripts/test-quick-chat-layouts.py`。设 `QC_SHOTS=<临时输出目录>`，运行 `/usr/bin/python3 scripts/qc-acceptance/gtk-gallery.py` 生成实截（无需截取桌面）。L1 另外运行 scripts/test-quick-chat-{activation,search}.py、scripts/test-audit-native.py。

| 实截图 | 暗 | 亮 |
|---|---|---|
| 悬浮输入 | [暗](ui/gallery/launcher-dark.png) | [亮](ui/gallery/launcher-light.png) |
| 紧凑胶囊 | [暗](ui/gallery/capsule-dark.png) | [亮](ui/gallery/capsule-light.png) |
| 经典浮窗 | [暗](ui/gallery/classic-dark.png) | [亮](ui/gallery/classic-light.png) |
| 沉浸全屏 | [暗](ui/gallery/immersive-dark.png) | [亮](ui/gallery/immersive-light.png) |

**回退**：设置 → 交互与快捷键 → 恢复原布局，或 `intentos-launcher --show --layout=classic` 临时进入旧界面。保留旧数据与快捷键，不启用任何 Shell 扩展。

### 录入、有候选和有正文的复核
第三轮把经典工具与欢迎语收紧，并换成同一枚静态环；低饱和蓝紫用于品牌/发送，琥珀/红保留给审批与风险。没有移除旧工具。隔离 Wayland 用真实 GTK 接收**合成**的本机候选与回复数据，而不是调用模型或读取真实文稿：
- 候选 680×228：[明](ui/gallery/choices-light.png) / [暗](ui/gallery/choices-dark.png)。主体为名称，右侧只给来源；同名时显示能区分的 desktop_id。系统默认浏览器仅在签发目录中才提示，不替代点击选择。
- 简短回答 680×298（之前固定 450），长回答受视口上限约束并滚动：[明](ui/gallery/answer-light.png) / [暗](ui/gallery/answer-dark.png)。插入/移除回复行时作一次有界的 Pango 文本测量，无逐 token 尺寸轮询；工具和审批详卡使用完整受限视口。
- 真实交互：在 Xvfb 真实点击环，得到 620×510 的“随问 · 显示与唤起”设置窗口，临时核心读回“原有方式”；[早期设置截图](ui/ring-settings-before-previews.png)为增补四布局预览前版本，不是最终设置稿。
- 修改后隔离 Wayland 48/48，CSS 错误 0，本轮画廊/切换测试在应用侧未出现 Gtk-WARNING / Gtk-CRITICAL。未使用真实模型、真实个人信息或真实审批动作。

### Independent desktop and focus review
- [Actual 1280×720 GNOME desktop with the launcher on a synthetic document](ui/desktop-document-and-launcher.png) · [actual four-mode Settings page reached via the ring](ui/ring-settings.png) · [document after dismissal](ui/desktop-after-dismiss.png). The underlying paper and all its text are a synthetic fixture, not personal data. The screenshots are not mockups.
- Private GNOME Shell 50.1 / Wayland: Shell's own headless test compositor reported a 680×78 GTK launcher at (300,337), and an independent 1280×688 document window underneath. These are observations, **not** guaranteed coordinates on other compositors. Only the launcher surface is tinted; this environment did not supply a verified background blur. The answer surface and the “off” setting use a solid background.
- The real GTK ring's clicked signal opened the real Settings process. After its compositor close, Mutter reported focus on “✦ IntentOS · 随问”; after the display-only toggle, focus returned to “行前笔记 · 合成文稿”. A separate isolated Xvfb pointer click hit the ring and opened the settings shown above. These are isolated UI/compositor observations, not a physical keyboard, screen-reader, IME, or everyday desktop sign-off.
