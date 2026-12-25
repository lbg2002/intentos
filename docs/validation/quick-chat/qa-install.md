# QC-10 · 安装与回退

- 源码安装：`scripts/install-ubuntu.sh`，有随包 `bin/` 时可传 `--prebuilt`。新模式默认**不部署/启用 Shell 扩展**。需保留已有扩展无需操作。全新安装想使用传统入口，可选 `--legacy-extension`，另行决定是否启用，原有扩展不会被覆盖。
- `--no-activate` 只准备文件，不调用用户 systemd。不要为了测试在日常会话执行启用或重启。服务若已运行不强制重启，以免中断任务。核对此后再手动重启。
- 发现不归本安装器管理的旧包装器、单元或菜单条目时先停止。查看冲突后，可用 `--adopt-legacy` 备份列出的同名普通文件。不会接管符号链接；默认不修改外部键位、聊天库、旧扩展与偏好。
- 新版本完整准备后一次切换 `intentos-install/current` 指针。失败未切换时保持旧的 current 指针；首次安装被中断可能有未生效的包装器，重跑安装修复。运行中的程序不热换代码。
- `scripts/install-ubuntu.sh --rollback --no-activate` 在最后两次成功的新格式安装之间切回；不把旧数据快照覆盖到新会话。首次升级旧式安装时，可在**核验活动任务并手动停止用户服务后**使用 `--uninstall` 还原备份的同名入口。卸载只移除摘要未变的受管入口，不删个人数据、用户修改的文件、历史扩展及版本备份。遗留旧扩展可在桌面扩展管理器恢复。不要用源码安装器卸载系统 DEB。
- DEB 构建：`cargo build --locked --release --workspace && bash packaging/deb/build-deb.sh 0.1.0+qc1`。系统单位使用 `/usr/bin/intentosd`；独立 GTK 入口装入完整相邻模块、CSS、设置、图标，Worker、ASR 和内置技能单独可达。通过 `dpkg-deb --contents FILE` 检查包清单。系统服务**不会自动全局启用**；安装验证必须在隔离账户或快照 VM。回到此前 DEB 用同一包来源普通降级；先核验活动任务与数据兼容，不能覆盖新生成的会话数据。
- 合成文件系统回归：`python3 scripts/qc-validation/test-install.py`。这不是物理桌面/升级重登入验收。
