# 随问真实输入、应用启动核验卡死：候选版同源验收
2026-12-25，R7000 实测；生产源码 **d60b0051ee756075c96d4edbea663b00aca61011**，tree ceb694ff81f93c1e14ea4e7756d0fa9338a67d79，候选版 0.1.0+qc.d60b0051ee75。仅断网隔离 GNOME 50.1 Wayland（合成 HOME、loopback HTTP mock、私有 D-Bus），未触及日常桌面/文件/账户，未在 R7000 装包，lbg 尚离线。

### 真实 GTK、真实 Rust、实际 SSE 服务
一次合成前置负例使用更早的QA核心（不是新产品对应SHA）：前三轮正常；第4轮HTTP503后又发起第二次非SSE请求，上下文从8条降到2条，30秒未完成。最终同源 Release 通过实际 Gtk.Application，窗口真实映射，编辑真实输入控件并触发发送按钮，正文必须映射才记为成功：

| 回合 | 界面终态 | 实际SSE提交次数 | 端到端时间 ms |
|---|---|---:|---:|
| 1 | 可见回答 | 1 | 533.41 |
| 2 | 同一会话可见续答 | 1 | 396.49 |
| 3 | 同一会话可见续答 | 1 | 397.24 |
| 4 | 503 明确错误，释放忙状态 | 1 | 96.77 |
| 5 | 同一会话恢复，可见回答 | 1 | 399.13 |

上游消息数量 2/4/6/8/8，前三轮有效上下文在第五轮仍存在；第4轮失败不会重复提交或伪造成功。不将 mock 响应速度当作真实模型延迟。

### 启动、核验、通知
启动 Rust daemon 时移除 DISPLAY、WAYLAND_DISPLAY 和旧 activation token；GTK 通过当前真实本地显示上下文，在私有 compositor 启动合成 Gtk.Application。仅在正确 Wayland qc-wl 且真实窗口 map 后记标记，实际 **1 次**。由于原生 Wayland 缺少可由核心可信观察的窗体身份，1.201s 后结束为“未能确认应用窗口”，而不是假冒窗口核验通过；flight=false、verification=false、窗口内核验栏实际不可见。私有会话D-Bus收到通用系统通知，无合成用户正文。物理键盘、用户 Chrome/WPS、真实模型和灵动岛自定义卡片未验收。

### 精确候选制品与真实安装
| 文件 | 字节 | SHA-256 |
|---|---:|---|
| intentos_0.1.0+qc.d60b0051ee75_amd64_user.tar.gz | 23924508 | ff5da97b2d11b2d40b7a0d0bb317b19ef5fb7796e32abb2ac0a66afb21799443 |
| intentos_0.1.0+qc.d60b0051ee75_amd64.deb | 18040180 | 929859a36059643b45445ad0a24ba2aa68fe6e0e0acb0cfa3e654a13636a2a96 |

从生产冻结中性只读 /usr/src/intentos 进行 cargo build --locked --offline --release --workspace，限制2并发。两包精确内嵌源码SHA，三个可执行程序逐一字节摘要一致；检查498个常规文件未命中所查个人构建目录和测试路径（不是通用秘密认证）。真实私有dpkg安装重装移除保留合成偏好；实际普通用户tar解压安装、13页设置、GTK启动器、真实IPC、候选身份读回、重装/回退/卸载保留合成偏好均通过。SHA256校验不等同GPG签名。R7000日常系统未改，lbg未能联网更新；没有宣称真实用户问答已经验证。详细原始JSON在相邻 qa-evidence/public-d60b0051ee75。
