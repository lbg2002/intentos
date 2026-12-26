# 随问回合/启动核验回归

- 原先 HTTP 模型失败时可能进入 CLI 或 submit_intent 后端，重复请求、遗失上下文、界面长期处于运行。现在已开始的直接 HTTP 回合若失败且没有已发生/不确定副作用，保留所选后端并返回明确终态；原预算以及已发生副作用的恢复保护仍保留。原明确的本机命令及确无已选模型时的离线入口不被擅自撤销。
- 一次标准隐私回合的响应丢失时，可通过 poll_turn_events 提交原 turn_id + session_id 只读获得既有有限期完成结果；错误身份、无完整双标识、私密回合不返回完成结果缓存，不重发网络请求、不另存用户对话。
- 原启动返回 requested_unverified 后没有任何真实核验，重复读取永久等于同一状态。现在状态为短暂 pending/requested_unverified，随后 verified 或明确 unverifiable/failed/denied/unknown；8s 上限，旧请求不重复启动。只有已绑定具体桌面文件的 StartupWMClass 和新增稳定 X11 window id 有读回证据才给 verified（仅表示观察到匹配窗口，不代表严格因果）；无工具、仅 Wayland、应用已存在但无法证明窗口新增时不能假定成功。
- R7000 只读现场测得原 systemd user 服务 active，但进程环境没有 WAYLAND_DISPLAY/DISPLAY/XDG_CURRENT_DESKTOP。独立 GTK 客户端可携带两个最小显示名称；核心按真实同UID的私有 runtime socket / 本地 X11 socket 验证，只在单次经过原 Broker 策略、具体 desktop identity 绑定的 GIO 启动和核验中设置。拒绝路径、远程显示、未知字段、未验证 socket；无 GUI 验证不能启动。未改变全局服务/宿主权限、未获取 XAUTHORITY/token 或其它进程凭据。
- 实测隔离 Xvfb＋私有 D-Bus，旧单一状态已替换为能终止的真实 IPC 启动凭据；GTK 目标映射首帧及失败 fixture 无重复。正常日用桌面浏览器、原生 Wayland 窗口焦点、真实模型账号没有验证。
