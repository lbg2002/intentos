# 独立私人助手回归（仅合成数据）

环境需支持无特权网络/PID 命名空间、bubblewrap、Python 3、GTK 4、GNOME Shell 和 DBus。给两个脚本传入同一份**冻结源码**、由其编译的 `intentosd` 以及分别**不存在**的证据目录。测试在独立 HOME、合成数据库、单独的图形会话或仅回环可用的命名空间内运行，不使用日常桌面、真实账户或模型。

```sh
scripts/qc-validation/private-agent/cross "$repo" "$intentosd" "$evidence/cross"
scripts/qc-validation/private-agent/core-gtk "$repo" "$intentosd" "$evidence/gtk"
```

- `cross`：同一数据库三次守护进程重启，切换 ZCode、模拟 HTTP、ZCode、HTTP，每轮新会话。检验默认不外传、正常记住/读回/替换/遗忘，查看本机身份不需要模型请求。此测试验证共享本地存储，不证明真实模型服务在线。
- `core-gtk`：独立原生 Wayland GNOME 下由同一真实守护进程服务 GTK 设置与悬浮输入框。先检验显式记忆、个人提示与模板的确认及过期编辑拒绝，再经提醒界面验证二次确认、返回不写入、暂停、恢复、取消和删除。最后经悬浮界面真实输入框/发送按钮/新对话按钮验证记住、跨会话召回和遗忘。以实际控件、可见对话内容及核心回读判定；不声称物理键盘和实际账户交互通过。
- 不触发外部应用或真实桌面提醒。合成命名空间中未启动门户/音频/位置服务的 GNOME 提示本身不代表应用失败，脚本据明确状态断言退出码而非将启动成功视作验收。
