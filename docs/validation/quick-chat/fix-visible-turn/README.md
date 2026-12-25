# 随问可见对话、启动核验与通知回归

R7000 / Ubuntu 隔离 Xvfb (1280×800), 临时 HOME、独立 session D-Bus、临时 Unix socket 模拟核心、无正常桌面/账户/模型数据。本测试不是实体快捷键、真实中文输入法、真实网络模型或灵动岛日常验收。

- 使用用户实际入口 `intentos-launcher.py --show --layout=launcher` 启动，隔离 XTest 键盘输入 `hello`、`second prompt` 两次 Return。临时 socket 测得严格两条请求、每条仅发送一次，显示完整问答并保持输入焦点。首轮窗体 692×318。 [首轮](real-entry-hello.png) · [续聊](real-entry-continued.png)
- `scripts/test-quick-chat-visible-turn.py` 实际 GTK 控件与合成后端：中文普通输入、英文 hello、未知“打开”、发送箭头、折叠后新回合打开、模拟 IME preedit 不误提交、计算、显式应用选择、短暂核验/点击只读核验、终态不重发、通知提交与失败降级、停止、审批可见、四种布局均通过。[中文与续聊](visible-reply.png)
- `scripts/test-quick-chat-stream.py` 校验流式增量、合并更新、精确 turn/session 丢包回执、拒绝异 session、明确 RPC error、无痕不查询回执。 `scripts/qc-validation/test-notifications.py` 验证固定短通知、去重、终态、无痕禁用及缺服务不重试。
- 系统通知以原生 Gio 通道提交，标准服务存在时不再重复显示蓝条；标准服务缺失/无痕/异常时仅短提示（2.8s），不承诺桌面通知实际显示。现有任务完成/审批背景通知仍遵守旧设置，审批卡片与对话正文从未转移到通知。等待应用启动确认最多5秒的只读观察窗口，后续查询不再重发。已发但无法观察新窗口的终态不冒称确认成功。
