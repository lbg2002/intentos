# IntentOS 本地私人助手 · 候选交付记录

**冻结版本** `0.1.0+qc.27e44e86807a`，完整源码 `27e44e86807aba9450e2f7f1fb2fe489ff096f00`；对照为原候选 `75c99a622a8083fc59ad5d13955dfc78c3405cdd`，升级实测的此前日用程序为 `d60b0051`。报告提交在冻结点之后，仅补验收证据。未改主分支，未创建正式 Release。

**结论：** 本次私人助手所列的核心使用路径经过同源实测，可进入受控使用。**不是全仓或所有历史能力验收通过**；未通过项与物理机边界在下方分列。详情点击[使用指南](../../tasks/private-assistant/GETTING-STARTED.md)及[工作包表](../../tasks/private-assistant/STATUS.md)。不要为了让测试通过而开放整个 HOME、复用私人账号或关闭沙箱。

[独立终审（确切冻结程序与指纹）](FINAL-INDEPENDENT-27e44e8.md)

## 制品与升级

R7000 `~/下载/IntentOS-私人助手-27e44e86807a/`，两种模式二选一：已用用户级安装则使用 user.tar.gz；不要混装 DEB。保留 SOURCE_COMMIT、intentos-release.json、SHA256SUMS；校验用 `sha256sum -c SHA256SUMS`。编译仅使用冻结源码、离线 Cargo 缓存和中性源路径；未将私人目录路径嵌入二进制。三个内置二进制逐字节核对两种包及冻结副本。

| 制品 | 字节 | SHA-256 |
|---|---:|---|
| `intentos_0.1.0+qc.27e44e86807a_amd64.deb` | 18,314,752 | `819a28d9726d7199c8f0cadbd062aaad7458f6da13edea0f12c55871b148ca2d` |
| `intentos_0.1.0+qc.27e44e86807a_amd64_user.tar.gz` | 24,158,651 | `051b27db3cd4de18c4c36146b3fd6e6f49aaf07581f8b552a8a3cfaeb64bed65` |
| `intentos-import-redact` | 4,655,680 | `73e82aa6d4460f773fdc32ccf7446a6d9ab020af0c9ede2c6b1c303505320df6` |
| `intentosctl` | 28,360,944 | `b821ef7b7297552d5b850e9202361109bda590462bcbf06d34a4e1f7889b3414` |
| `intentosd` | 29,923,400 | `0a40d1d866a4721e9e0d94cdcb97eafa7f2e558429754271c5acc0cb5ada085a` |

在合成旧安装，先从旧守护进程的私有 socket 建立一条普通事实及明确目录授权，结束旧进程，再按实际用户安装器升级启动新版本，核实相同记忆 ID、内容、授权；切回旧版本再读回同一数据。独立 dpkg 环境的安装、重装、卸载和用户数据保留亦通过。该测试不证明阅读了真实用户配置，也不会替换其当前运行进程。补充[旧悬浮窗保留未发草稿、核心热切换实测](LIVE-OLD-LAUNCHER-27e44e8.md)，证明混合版本的功能兼容；新版悬浮窗独有控件需旧进程自然退出后重新打开。真实机器如仍有编辑/审批/草稿，不要强制结束；实际安装状态由该机器的交付回执另记。

## 同源验收与限制

| 场景 | 实际结果 |
|---|---|
| 记忆与模板 | 同一库三次服务重启、ZCode→HTTP→ZCode→HTTP、四个新会话；记住/本地问名/改名/遗忘/拒绝陈旧写入与删除。GTK 原生输入框“发送→新建对话”确认记住及不复活；编辑入口、提示词单独授权、模板只填草稿。 |
| 按需使用与历史隔离 | 合成 HTTP 与强制沙箱的合成 ZCode 分别捕获实际请求，未共享不带身份、显式共享只带匹配字段、关闭后不再带旧正文。换后端/重启不重放原始历史；正常公开对话可续接。文件提及只从仍获准的绝对路径元数据按需返回，旧句子不参与检索排名；软件清单不含原始启动命令。核心正/负筛选回归通过。 |
| 技能 | 真正的随问→daemon→两条传输；内置静态 Skill 在相关普通请求出现在实际请求中，无关、严格或临时模式不出现，同名私有技能不会替换。另在无网/无账号的已安装 ZCode CLI 0.18.4 发现21个技能、目标唯一、0诊断；不代表真实供应商回答质量。 |
| 最近打开及文件阅读 | GTK 与本机随问“昨天打开的PDF”按本地日历和类型、授权范围过滤；一次上游请求也不需要，近期 mtime/提及不冒充打开事件；撤销立即生效。确认一次可本地阅读 TXT/MD/压缩 DOCX，章节另行确认；取消、重放、换文件、撤销均拒绝。真正的GTK选择器启动/取消已测试；成功选中的合成路径送入同一回调，后续实际 GTK 控件+私有socket；未模拟物理鼠标选中文件。PDF正文/扫描件/全盘自动提纲不启用。 |
| 主动提醒 | 实际 CLI + 核心 + 合成接收方的私有D-Bus，暂停/恢复/到期/重复/重启/取消/删除；SQLite短时占用解除后自动完成，发送后记账失败只重试记账，不重复通知。原生设置控件检查“返回不写入、确认才保存”。已测试协议，不冒充用户在物理锁屏看到通知；不自动发消息/执行脚本。 |
| 既有随问 | 同源五轮原生GTK已覆盖发送、故障及恢复、普通话题延续、受控单次应用派发与泛化通知；13页设置、launcher及新旧安装可回退。没有使用真实模型或私人历史。 |

**短程进程空闲样本：** 独立 Wayland 软件渲染，状态稳定后每秒1样本；每组31样本/约30秒。表内RSS仅该 PID，不是系统总量。

| 状态/进程 | CPU平均（单核） | RSS P95 MiB | FD范围 |
|---|---:|---:|---:|
| hidden/core | 0.00% | 27.76 | 19–19 |
| hidden/gtk | 0.00% | 104.04 | 13–13 |
| no-window/core | 0.00% | 25.11 | 19–19 |

健康且无待办时，新增提醒调度仅等待唤醒，无常驻额外守护进程；该采样不测整机瓦数或日常续航、长期内存、高负载、锁屏/睡眠、真实多屏快捷键及真实模型账户行为。

## 全仓原始回归与逐项对照

相同 R7000、空 HOME/XDG、隔离 PID/IPC/网络、临时总线、锁定离线依赖。候选 `cargo test --locked --offline --workspace --no-fail-fast`：**257 通过、18 失败、1 原有忽略**；旧源码同等外层隔离：**239 通过、18 失败、1 忽略**。旧源码在单独空 Cargo target 从头构建；先前曾因中性源码路径共用旧指纹出现协议编译不符，该次未计入。两次18个失败名称完全相同，17项的错误信息也一致（忽略线程号/源码行号）。唯一不同为按新权限语义改写的同名 Wave3 文档测试，已做单层正反复测。8个同一方法在受支持的单层正常环境通过，其余10个仍未证实完整通过；不把分开运行的结果混算为一次“全绿”。

| 失败测试（唯一方法名） | 旧源码同环境 | 出错点 / 单层正常环境 |
|---|---|---|
| `cli_bwrap_sandbox_blocks_workspace_write_secret_dir_and_cmdline_leak_while_bridging_broker` | 同项未过 | 第二层 userns 探测失败，复杂沙箱专测未在日常会话复测；未开放回退。 |
| `cli_chat_only_mode_omits_protocol_and_strips_forced_tool_calls_with_zero_broker_exec` | 同项未过 | CLI 启动前 UnverifiedRejected；**精确同源单层复验通过**（冻结全仓的同一个 lib 测试二进制，0.33 秒、1/1，203 个被过滤）。 |
| `test_m1_cli_broker_bridge_executes_tool_call_and_suspends_on_pending_approval` | 同项未过 | 预期合成CLI完成、实际 failed。单层实际核心ZCode正常请求已测，此特定旧测试未复核。 |
| `e2e_sandboxed_pi_worker_gateway_approval_and_undo` | 同项未过 | worker 未启动，未到 awaiting_approval；**精确单层复验通过**。 |
| `e2_staging_diff_commit_and_undo_closed_loop` | 同项未过 | 私有挂载未建立；**同冻结源码单层原生测试通过**，只在合成目录 staging/commit/undo。 |
| `workflow_resource_drift_fails_safely_and_e2_discard_cleans_up` | 同项未过 | 同一挂载前置；**精确单层复验通过**（漂移及丢弃）。 |
| `m1_test1_turn_engine_modularized_and_cli_broker_bridge_unifies_execution` | 同项未过 | 文件分层尺寸断言通过，失败发生在后续 CLI 预期 completed/实际 failed；此整体项未复核。 |
| `m2_test3_controlled_terminal_c0_c4_sandbox_and_anti_bypass` | 同项未过 | 套层 userns 前置检查拒绝；C0/C1已有单层正例，整项仍未核。 |
| `m2_test4_six_real_diagnostic_and_software_provider_scenarios` | 同项未过 | 合成环境中 /usr/bin/ls 的 ELF dependency.inspect 健康断言未通过；没有读取个人进程/服务清单来伪造实机结果。 |
| `p0_10_chat_only_allow_broker_tools_false_blocks_system_tools_identically_on_http_and_cli` | 同项未过 | 合成 CLI 在双层隔离中未完成。冻结版双传输聊天模式另测通过；不代替此用例。 |
| `p0_11_real_cli_os_sandbox_blocks_unauthorized_write_forbidden_read_and_cmdline_leak` | 同项未过 | Linux gate bwrap_userns_ok=false，未以其他驱动降低门槛。 |
| `p0_12_pi_worker_mutates_step1_crashes_step2_coordinator_halts_native_fallback_zero_replay` | 同项未过 | 预期两个合成worker回合，实际上游0次；该故障恢复路径不可由普通Pi成功外推。 |
| `p1_05_h10_warm_pi_worker_reuse_incognito_isolation_and_idle_eviction` | 同项未过 | 启动未完成；**精确单层复验通过**（复用/无痕/空闲退出）。 |
| `anti_bypass_blocks_shells_inline_code_flags_symlinks_secrets_unauth_writes_and_tcp` | 同项未过 | 环境不提供所需的第二层隔离，命令状态无预期退出码；未在个人会话复现复杂情形。 |
| `c0_df_and_free_succeed_in_real_bwrap_readonly_sandbox` | 同项未过 | 外层内探测 bwrap_userns_ok=false；**精确单层复验通过**（只读 df/free）。 |
| `c1_rg_find_and_git_status_succeed_inside_authorized_tempdir_in_bwrap` | 同项未过 | 外层返回 Denied；**精确单层复验通过**，只用临时授权 git 目录。 |
| `c2_reversible_write_requires_approval_snapshots_changeset_and_undoes_plus_redacts` | 同项未过 | 预期 Exited、实际 Denied。另有真实 E2 合成文件撤销通过；不是此综合场景通过。 |
| `wave3_e2e_chinese_desktop_docx_chapter_open_and_zero_noise_recall` | 同项未过 | 外层模拟模型收到0次请求。**精确单层复验1/1**（真实假模型至少两次请求、提示不含路径/正文，中文DOCX章节本机有正例）；旧版同名测试查的是不同旧功能，结果不强行等价。 |

独立的单层复测使用同一源码、临时空 HOME/XDG、无真实总线/凭据，保留生产沙箱；不在用户桌面重放可能有副作用的操作。补充 CLI 单层使用冻结全仓同一 lib 测试二进制（SHA256 `e4c87e918d6bdcf0a81c0a9e05d0e8af9274f16dba0fdae351fd4a178de20d9c`）独立复验，退出码 0。表中没有补测的一律不标通过，不能据此宣称其真实完整行为。

### 复核与证据

- 离线发布编译日志 SHA-256：`7c79b3ddf22ab7dac0f442819990528bbf96edb16733b4afe682d4156aa9d9de`。
- 完整候选回归 SHA-256：`90f34c1fd651537ed7731b9225b5de73f58ca7ede24c16b3e6746b19b5540e04`。
- 完整旧基线回归 SHA-256：`39a70481ba2b2c5e0bd5fc6a267e57ecb21cdf8a5cd36850f869c629420a1c20`。
- 5轮真实界面 JSON SHA-256：`305ad919a5290b07f41776280239b2076bcd340cc169184db31902a234a59aae`。
- 最近记录真实界面 JSON SHA-256：`6562e960f1bfff6c7b17a906fccb736628275e13e341e631915b86f2919fc0e3`。
- 版本升级回滚 SHA-256：`fd0f375225f25409cad8d1823e8f633df8f5e7e6d87cd638c1350149a78a4c50`。

复现入口：`scripts/qc-validation/private-agent/{cross,core-gtk,document-gtk,idle,upgrade-pair}`、`scripts/qc-validation/{test-hotfix-gtk-e2e.sh,test-recent-history.sh,test-active-local-skill.sh}`、`scripts/{test-personal-memory-real.py,test-private-memory-cas.py,test-outbound-history.py,test-selected-document-local.py,test-private-reminders.py,test-zcode-local-skill.sh}`。始终使用测试用的新目录与假后端，不能用用户真实记录做验收。
