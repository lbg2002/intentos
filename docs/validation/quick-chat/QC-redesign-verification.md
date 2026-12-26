# IntentOS × 随问 · 视觉与交互重构验证记录

- **基线分支 / 提交**：`feature/quick-chat-integration` (`1e3f03d`)
- **测试环境**：Ubuntu 26.04.1 LTS · GNOME Shell 50.1 · GTK 4.22.4 · libadwaita 1.9.1 · 隔离 `dbus-run-session` + `gnome-shell --headless --wayland --no-x11 --virtual-monitor 1440x900`
- **隔离原则**：全部测试、截图与性能采样均在临时 `HOME`、`XDG_RUNTIME_DIR`、`INTENTOS_BASE_DIR` 与 `GSETTINGS_BACKEND=memory` 中完成，未修改日常 GNOME 会话、快捷键、已安装路径或个人历史。
- **Rust 核心**：未改动任何 `crates/` 代码、权限策略、审批门禁或后台服务；零新增常驻进程，零 WebView。

## 一、自动化回归测试

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| Python 语法编译 | `/usr/bin/python3 -m py_compile desktop/gtk-fallback/*.py desktop/settings/*.py` | PASS |
| 原生客户端传输契约 | `/usr/bin/python3 scripts/test-audit-native.py` | PASS (GTK & GNOME 各 4 场景) |
| 唤起与快捷键契约 | `/usr/bin/python3 scripts/test-quick-chat-activation.py` | PASS (4/4) |
| 内存搜索与安全算术 | `/usr/bin/python3 scripts/test-quick-chat-search.py` | PASS |
| 流式归并与单帧节流 | `/usr/bin/python3 scripts/test-quick-chat-stream.py` | PASS (3/3) |
| 审批作用域与取消契约 | `/usr/bin/python3 scripts/test-quick-chat-approval.py` | PASS (4/4) |
| 显示偏好与契约门禁 | `/usr/bin/python3 scripts/test-quick-chat-settings.py` | PASS (8/8) |
| 应用内更新后端契约 | `/usr/bin/python3 scripts/test-intentos-update.py` | PASS (4/4) |
| 启动器 GTK4 冒烟 | `intentos-launcher.py --smoke-ui` (隔离 Wayland) | PASS (`css_errors: 0`) |
| 设置中心 13 页冒烟 | `intentos-settings.py --smoke-ui` (隔离 Wayland) | PASS (`pages_verified: 13`, `css_errors: 0`, `pygi_warnings: 0`) |
| 四布局 48 个有向切换 | `scripts/test-quick-chat-layouts.py` (隔离 Wayland) | PASS (`draft/generating/approval/scrolled` 各 12，0 执行，0 CSS 错误) |
| 设置与更新交互流 | `scripts/test-intentos-settings-update.py` (隔离 Wayland) | PASS (模拟更新后端，13 页双向导航) |

## 二、隔离 GNOME 50.1 Wayland 性能实测

### 2.1 搜索与流式微基准

| 指标 | 实测值 |
| --- | ---: |
| 10,000 应用索引构建（`Catalog`） | `42.96 ms` |
| 10,000 应用平均查询（`find`） | `0.455 ms` |
| 10,000 条流式 delta 归并（`TurnPreview` + `LatestFrame`） | `12.56 ms`（合并为 `1` 次 UI 绘制） |
| `measure-search-frame.py`（1,000 应用，100 样本，含绘制） | P50 `13.01 ms` / P95 `14.76 ms` / Max `23.72 ms` |
| `measure-search-frame.py`（10,000 应用，100 样本，含绘制） | P50 `13.10 ms` / P95 `14.20 ms` / Max `92.18 ms` |

### 2.2 启动与热唤起延迟（独立会话 20 冷 / 100 热）

- `measure-gtk.py --count 20 --hot 100 --layout=launcher`（无错误，100% 逻辑可编辑焦点）：
  - 冷启动：`p50 = 348.48 ms`、`p95 = 358.48 ms`、`max = 378.72 ms`
  - 热唤起：`p50 = 107.80 ms`、`p95 = 126.87 ms`、`max = 147.72 ms`（采样期间有并发测试合成器运行）

### 2.3 同会话 A/B 基线对照（消除环境噪声）

| 指标（同一隔离 Wayland 会话依次运行） | 基线 `1e3f03d` | 重构后 | 变化 |
| --- | ---: | ---: | ---: |
| GTK 空闲可见 RSS (`3×1s`) | `205.34 MiB` | `204.24 MiB` | `-1.10 MiB (-0.5%)` |
| GTK 空闲单核 CPU 均值 | `0.000%` | `0.000%` | `0.000%` |
| 冷启动 GTK 首绘 P50 / P95 (`n=5`) | `343.10 / 353.37 ms` | `352.84 / 362.00 ms` | `+2.4%` |
| 热唤起 GTK 首绘 P50 / P95 / Max (`n=50`) | `102.98 / 116.46 / 122.51 ms` | `106.21 / 118.14 / 124.10 ms` | `+1.4%` |

### 2.4 60 秒隔离空闲采样（`31 × 2s`）

| 进程 / 状态 | RSS P50 / P95 / Max | 单核 CPU 均值 |
| --- | ---: | ---: |
| `intentosd` (`idle-hidden`) | `25.15 / 25.15 / 25.15 MiB` | `0.0%` |
| `intentosd` (`idle-visible`) | `25.20 / 25.20 / 25.20 MiB` | `0.0%` |
| GTK 客户端 (`idle-hidden`) | `164.89 / 164.89 / 164.89 MiB` | `0.0%` |
| GTK 客户端 (`idle-visible`) | `164.95 / 164.95 / 164.95 MiB` | `0.0%` |

> 注：以上为本机 headless GNOME 50.1 Wayland 隔离软件栈下的 RSS（含 Mesa/GPU 驱动映射），绝对值高于历史容器基线，但同会话 A/B 对照确认重构未增加内存或 CPU 开销。

## 三、尚未在物理日常桌面验证的项目

- 日常物理全局快捷键从按下到显示器的端到端光子延迟
- 真实 Fcitx 中文输入法候选窗定位与选字交互
- 物理双屏热插拔、混合 DPI 缩放与竖屏工作区避让
- Orca 读屏无障碍逐项播报体验
- 真实已登录大模型（ZCode / Codex / OpenAI API / DSH）流式首字与长对话压测
- 物理功耗计整机瓦数 / 续航及 600 秒 L4 独占参考机长时浸泡
- 真实浏览器 / WPS / 文件管理器启动后的窗口前置与焦点交接
