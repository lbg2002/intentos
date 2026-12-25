# QC-03 · 原生悬浮条与本地候选
基线 9d7ea82；依赖 QC-01。试用：`intentos-launcher --show --layout=launcher`。不替换原默认或扩展。环打开交互设置，加号保留明确的剪贴板、语音、会话与经典工具。本人键入的应用名只查缓存，按键不发网络或扫描磁盘；候选与本地算术不写聊天或进入模型。使用核心签发目录代次、desktop_id、单次请求 ID。UI 不解析 Exec 和 shell，不直连工作进程。拒绝无痕、未取得安全状态或严格/只读模式的快捷启动；核心必须再次检查。启动不明时只能按“核验”读原请求。缺失目录不启动。
- L1：scripts/test-quick-chat-search.py 通过，包含计算、超限、除零、歧义、中文和拼音、含应用名的问句；scripts/test-audit-native.py 旧契约通过。隔离 GTK CSS 解析 0 错误。
- lbg Ubuntu / 私有 X11 Xvfb 1152×820、私有 session bus、临时 HOME，在源码实际入口启动，再从第二个进程 toggle/show 传入算术式；同一窗口 4194309，空白 680×78、结果 680×136。实截 [空白](ui/stage.png)、[计算](ui/calc.png)；不是日常 Wayland/多屏、也不是相机/互联网操作。
- 真正 Broker 端应用启动、二次激活、安装/卸载、物理焦点及独占性能依赖核心/QA 各自报告，不以该 UI 测试代替。
