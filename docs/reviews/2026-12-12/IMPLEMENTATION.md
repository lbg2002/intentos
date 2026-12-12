# 审查修复与验证记录 · 2026-12-13

[原审查](README.md) · [基线 a419871](https://github.com/lbg2002/intentos/commit/a4198710ef3b555bb3ca84ad44e1db25b2790f05) · [代码差异](https://github.com/lbg2002/intentos/compare/a419871...ec17e04)

本次交付覆盖 11 项审查问题。Rust 工作区仍有与基线同名的 16 项失败，未通过整机发布验收。没有变更 SC 批次的验收状态或放宽隔离要求。

## 实现与取舍

| 编号 | 修改 | 证据与边界 |
| --- | --- | --- |
| 01 | 三端切换时分离会话并清理历史提示，忙时不允许直接切换。无痕停用个人面板，服务端在读面板前检查策略，嵌套工具采用更严格的策略 | 模拟无痕断线、忙时切换、严格隔离面板和嵌套工具通过。新开普通会话可通过历史回到原对话 |
| 02 | Web 删除关键词控制播放器及客户端二次提交，GTK、GNOME 只读查询原回合，Web 提供核验操作。保留服务端账本控制的后端降级 | 只支持能处理 send_quick_chat_turn 的守护进程。建议桌面端和 daemon 同步更新。旧 daemon 不支持时不会自动切换到另一执行接口 |
| 03 | 服务端负责持久化，以会话、回合与最终阶段生成稳定消息 ID，事务内判重后写消息与 FTS，只有新记录更新实体和计数 | 同一回合重复提交只保留一对消息，主动重复文本另计。没有 ID 的旧记录请求仍独立处理。实体统计在消息事务之后，进程此时崩溃可能少计，未清理历史重复数据 |
| 04 | 在序号锁内广播，终态后丢弃晚到进度。SSE 初始回放和追赶显式发送 gap；三端过滤旧序号，遇到缺口停拼并等待最终结果 | 300 个事件淘汰前 44 个、终态顺序、Web 断流回填通过。原回包也丢失时只能核验状态，不能复原丢失的正文 |
| 05 | Web 思考块不再用原文兜底，预览缓冲不完整标签，保留代码示例 | 浏览器测试覆盖分片、纯思考、行内代码和混合正文。服务端供应商自己的清洗仍独立生效 |
| 06 | 复用 poll_turn_events，新增可选 wait_ms，最长 1500 ms。客户端请求 1200 ms 并对空返回退避，停止任务清理定时器。SSE 检测断开 | 订阅唤醒、取消和旧非阻塞接口通过。长轮询可在等待期立即唤醒，两次请求间仍可能有最多 1 秒退避。未测真机功率 |
| 07 | Web 每帧合并更新，按段复用已完成 DOM，复制按钮委托，最终回复校准。上滚时暂停跟随，提供回到最新。原生端保留 260 字尾部和一个截断标志位 | 浏览器复用段落与最终 HTML 对照通过。标签解析仍检查全文，单段超长文本仍有优化空间 |
| 08 | 软件目录解析与运行态快照分开。解析结果最多缓存 120 秒，常规列表运行态复用 1 秒，仅运行中查询主动更新。目录指纹、解析、进程及辅助工具探测移出异步工作线程 | 原有并发合并、热缓存、目录失效测试及新增仅运行中检查通过。采用按需刷新，未引入后台桌面订阅。列表保持打开时需下次请求才刷新 |
| 09 | 为活跃记忆添加两个部分索引，时间相同按 ID 排序。版本 4 迁移和内存建库共用 SQL | 从 v3 重开及内存查询计划测试通过。升级前建议保留数据库备份，首次建索引需要额外空间 |
| 10 | 从 broker_bridge 拆出 trace.rs，从 turn_checkpoint 拆出 events.rs，原导出路径保留。客户端统一由守护进程决定执行和持久化 | 工作区编译成功。执行裁决、权限与账本仍在原模块。未全面重写上下文与执行器 |
| 11 | Web 增加待核验和部分完成面板、只读执行记录、二级范围授权、窄屏布局、键盘焦点、减少动态效果与节能显示开关 | 引擎切换面板中可切换节能显示。Chromium 检查 360、1080、1280 px 头部边界，审批拒绝和回到输入状态。GTK/GNOME 未做整套视觉改版 |

## 回归结果

在 Debian 13 隔离环境使用 Rust 1.100.1、Node 24.24.0、Python 3.12.16。系统只有 libsqlite3.so.0，编译时通过临时 LIBRARY_PATH 链接已有运行库。基线独立检出，工作区均使用同一 Cargo.lock 和串行测试参数。最终一次 Rust 回归后仅调整了原生客户端与独立脚本、文档，原生模拟用例已重跑。

| 范围 | 结果 |
| --- | --- |
| 基线 Rust 工作区 | 217 通过，16 失败 |
| 修改后 Rust 工作区 | 221 通过，16 失败。按测试名称排序对比，新增失败 0 |
| 新增 Rust 测试 | 事件缺口与终态、长轮询唤醒、记忆隔离与去重、数据库升级全部通过 |
| 原生客户端模拟 | 两端各 4 种情况，断线、stub、正常、待审批均通过。未连接实际桌面 |
| Chromium 离线测试 | 无痕请求、响应丢失、只读核验、分片、重复、缺口、晚到事件、节能模式、审批拒绝通过。RPC 为模拟数据 |
| 静态检查 | 修改的 Rust 文件 rustfmt、JavaScript 语法、Python 编译和 git diff --check 通过 |

复测命令从仓库根执行。浏览器测试需要 Python Playwright 和 Chromium，可用 CHROMIUM 指定可执行文件。

```sh
cargo test --locked --workspace --no-fail-fast -- --test-threads=1
cargo test --locked -p intentosd --lib -- audit_ h09_local --test-threads=1
python3 scripts/test-audit-native.py
python3 scripts/test-audit-web.py
node docs/reviews/2026-12-12/probe.mjs
python3 docs/reviews/2026-12-12/plan.py
```

### 索引成本

SQLite 3.53.1 内存库，合成数据含 10% 归档记录，每个查询预热一次并执行 20 次，取最近秩 p95。写入和体积各取一次，写入含建表后的初次批量插入。两组使用相同的稳定排序 SQL，返回内容逐项相等。单位为毫秒，体积为 KiB。数值按「无索引 → 有索引」列出。

| 行数 | 最近 100 条 p95 | 指定主题 p95 | 批量写入 | 数据库体积 |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 0.636 → 0.140 | 0.040 → 0.002 | 2.2 → 1.5 | 108 → 184 |
| 10,000 | 5.547 → 0.148 | 0.483 → 0.002 | 7.4 → 20.4 | 928 → 1,696 |
| 100,000 | 102.118 → 0.165 | 4.600 → 0.002 | 112.8 → 238.3 | 9,508 → 17,484 |

两条查询均消除了临时排序树。索引适合频繁读取最近记录的用法，大批导入会增加写入成本。原报告的 Markdown 探针仍只衡量文本转换，不能换算为桌面帧率或节电比例。

### 未通过与未执行

当前主机不支持可用的 Bubblewrap 用户命名空间或 Landlock，部分启动返回 Operation not permitted。语音自检返回 onnxruntime_available=false，网络诊断未获得预期接口。另有分类与状态断言失败，不能直接归因于环境。以下 16 项在基线和修改版均失败，仍需逐项排查。

- `backend_bridge::providers_cli::tests::cli_bwrap_sandbox_blocks_workspace_write_secret_dir_and_cmdline_leak_while_bridging_broker`
- `backend_bridge::providers_cli::tests::cli_chat_only_mode_omits_protocol_and_strips_forced_tool_calls_with_zero_broker_exec`
- `backend_bridge::tests::test_m1_cli_broker_bridge_executes_tool_call_and_suspends_on_pending_approval`
- `diagnostics::tests::m2d_scenario5_network_diagnose_service_and_package_inspect_real_host`
- `speech_hub::tests::test_asr_runner_script_self_test_passes`
- `terminal_agent::tests::anti_bypass_blocks_shells_inline_code_flags_symlinks_secrets_unauth_writes_and_tcp`
- `terminal_agent::tests::c0_df_and_free_succeed_in_real_bwrap_readonly_sandbox`
- `terminal_agent::tests::c1_rg_find_and_git_status_succeed_inside_authorized_tempdir_in_bwrap`
- `terminal_agent::tests::c2_reversible_write_requires_approval_snapshots_changeset_and_undoes_plus_redacts`
- `e2e_sandboxed_pi_worker_gateway_approval_and_undo`
- `m1_test1_turn_engine_modularized_and_cli_broker_bridge_unifies_execution`
- `p0_10_chat_only_allow_broker_tools_false_blocks_system_tools_identically_on_http_and_cli`
- `p0_11_real_cli_os_sandbox_blocks_unauthorized_write_forbidden_read_and_cmdline_leak`
- `p0_12_pi_worker_mutates_step1_crashes_step2_coordinator_halts_native_fallback_zero_replay`
- `p1_05_h10_warm_pi_worker_reuse_incognito_isolation_and_idle_eviction`
- `m2_test3_controlled_terminal_c0_c4_sandbox_and_anti_bypass`

真机验收仍为 blocked。本环境缺少 GTK4 introspection、GNOME Shell 会话和目标机器的能耗计数。按原报告依次检查实际桌面启动/退出、审批恢复、取消首字延迟、空闲唤醒与功耗、缩放与真实播放器状态。未发布安装包或启用额外权限。
