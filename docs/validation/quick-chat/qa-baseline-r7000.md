# R7000 基线 · 2026-12-25

IntentOS `9d7ea82`，donor `9b18496`；AMD Ryzen 7 4800H、Ubuntu 26.04.1、Linux 7.0.0-43-generic、GNOME Shell 50.1，插电、balanced、schedutil。私有测试 HOME/XDG、独立 PID/网络 namespace（仅 loopback）、独立 D-Bus。测试没有使用个人会话、API 密钥或目标用户桌面。不同硬件不能替同机候选对照。

| 检查 | 真实结果 / 范围 |
|---|---|
| Rust 全量，`cargo test --locked --workspace --no-fail-fast -- --test-threads=1` | 228 pass，9 fail，见下；不能沿用手册早期记录。|
| fmt / Clippy 所有 targets -D warnings / locked workspace Release | 三项成功，rustc 1.96.0。|
| Native audit | 4 种场景分别走现有 GTK 与 GNOME 脚本；通过协议模拟，不是物理输出。|
| 离线 Web audit | 最初系统 Python 缺 Playwright；补隔离 Playwright 1.58.0，用实际已安装的 Chrome（合成请求）通过视口、eco、无痕断线、只读核验、重复、缺口与审批拒绝。|
| donor 288 tests | 第一次私有 PID namespace 的 PGID=1 触发 R2.1 测试自身的组身份前置条件，287/288；同一 namespace 中 `setsid --fork --wait node --test tests/*.test.js` 288/288。|
| GNOME 50.1 Wayland、1280×800、纯软件渲染 | 第一次 headless 初始化缺少测试 system bus；改为将“system”地址显式指向独立测试 bus，compositor 正常启动。两个原生入口 smoke 签报正常（设置 11 页、launcher 暗/亮主题），证据不涉及真机快捷键/IME/物理屏。|
| QC-10 打包改动单项回归，运行基线 Release 二进制 | 合成 HOME 执行实际 `--prebuilt --no-activate`，在 / 运行已装入口；daemon/CLI 均报告 0.1.0，GTK smoke RPC 获取 104 个能力、返回 pi-adapter 模式。成功制作 amd64 DEB（非最终候选）。|
| 核心资源 | 对照中设备掉线。先前第一次计时工具把空 params 传给单元变体 GetStatus，实测返回 parse error；这一统计作废。改用仓库脚本 measure-core.py，不把超时当作延迟。离线时进行中的空闲采样未取到最终原始结果，不宣称 10 分钟通过。|

### 9 项失败（未改动基线的原始测试名）

| 测试 | 观察与分类 |
|---|---|
| `tests::sandbox_enforces_readonly_workspace_private_tmpfs_and_credential_masking` | 不能在外层隔离内再启用 bwrap，回落 Landlock，合成私密文件遮蔽断言失败；不能宣称安全等价。|
| `backend_bridge::providers_cli::tests::cli_bwrap_sandbox_blocks_workspace_write_secret_dir_and_cmdline_leak_while_bridging_broker` | 同一受限环境，合成测试的配置只读限制未达到预期；真实密钥没有参与。|
| `diagnostics::tests::m2d_scenario5_network_diagnose_service_and_package_inspect_real_host` | 隔离中没有呈现宿主软件包数据库；installed 断言失败。|
| `speech_hub::tests::test_asr_runner_script_self_test_passes` | 系统 Python 无 numpy，ASR 自测未启动。|
| `terminal_agent::tests::c0_df_and_free_succeed_in_real_bwrap_readonly_sandbox` | 需要真实 bwrap + 嵌套 userns，不接受 Landlock。|
| `terminal_agent::tests::c1_rg_find_and_git_status_succeed_inside_authorized_tempdir_in_bwrap` | 预期 bwrap，实际 Landlock。|
| `m2_test3_controlled_terminal_c0_c4_sandbox_and_anti_bypass` | bwrap_userns_ok 前置条件不满足。|
| `m2_test4_six_real_diagnostic_and_software_provider_scenarios` | 隔离环境不能提供真实系统软件提供者；断言 false ≠ true。|
| `wave5_test4_speech_hub_config_streaming_model_download_and_asr_runner_selftest` | 同一 numpy 依赖缺失。|

两条有关 Landlock 的结果须作为真实的安全限制，不能将所有失败归咎于“没连设备”。没有绕过审批或开启风险能力。倘能取得原始 stdout，只对无私密正文版本归档，日志留在隔离工作区。

重连补测：使用正确的只读协议信封，Release 核心从进程创建到私有 Unix socket 首次成功回复（新空数据目录、OS 缓存未清）：20/20，P50 76.79 ms，P95 102.08 ms，最大 107.99 ms。这不是 GTK 首帧或快捷键延迟。见 qa-evidence/r7000-baseline.txt 中原始20次采样、测试摘要与完整原始日志的 SHA256。
