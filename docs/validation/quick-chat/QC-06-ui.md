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
