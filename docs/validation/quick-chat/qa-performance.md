# QC-09 · 可复现的基础测量

只在测试账户/隔离 HOME 上启动目标。以同一台机器、同一桌面、同一合成语料、相同工具链分别编译基线及候选 Release，关闭并行编译。按验收手册在关闭、隐藏、静态显示下各采十分钟。下列命令**只观察指定 PID**，不会搜索桌面进程、读取聊天、命令行或 FD 指向；不要把多个进程 RSS 直接相加当作物理内存。

    python3 scripts/qc-validation/test-profile.py
    python3 scripts/qc-validation/profile-pid.py "$isolated_pid" --interval 10 --count 61 > samples.json

输出原始单调时间、RSS/描述符/线程计数、CPU 用户态+内核态 jiffies，给出最近秩 P50/P95、峰值与单核 CPU 均值。PID 提前退出或重用立即结束、非零退出、保留失败记录；不能把残缺样本作为十分钟通过。核心、GTK、Worker 各自单列；没启动的 Worker 不冒充“0 字节”。

外部按键→首个可输入帧、终端返回时间、GTK 报告已映射、模型首 token、合成流首增量是**五种不同指标**。没有输入注入/帧呈现/任务协议计时证据的，必须写未测。没有测量仪器与独占参考机不得由 CPU/RSS 推断功耗、电池续航或宣称 L4 达标。

### 不依赖扩展的状态通知

显式启用、非无痕且窗口已收起时，完成、失败或待确认事件只发原生系统通知。固定状态名不会泄露正文、路径、项目与错误细节，不提供审批按钮。同一回合用临时随机 ID 替换卡片；最后 256 个回合在内存去重，不新增定时器、服务或磁盘日志，不自动抬起应用。桌面通知不可用时，仍在原 UI 查看状态，不启动第二条传递通道。

灵动岛若已由用户配置为承接系统通知，可以接收同一通知。不额外调 CLI/MCP、不双发；不承诺扩展特有的进度卡。无扩展或不支持背景模糊，独立窗口、普通系统通知和窗内高不透明背景可用。

### 复跑每态 600 秒，防止证据覆盖

在**断网、合成 HOME、独立会话 D-Bus 和 GNOME Wayland compositor** 内，显式设置 QC_ISOLATED_DESKTOP=1；无需系统级安装。每一状态独立私有 bus，运行

    python3 scripts/qc-validation/measure-idle-state.py /path/to/intentosd /path/to/checkout hidden /path/to/new-run-ID/hidden

将 hidden 换为 visible 或 no-window。旧版本只测 no-window、visible，额外传 --legacy。独立采样的每次 output 必须是新目录（已存在立即拒绝），分进程以 .partial 写入，61/61 个样本全部验证后才命名为 JSON 并写 complete.txt。短间隔冒烟用 --interval=.2 --count=3，不能作为 600s 性能证据。show/hide 要求实际 GTK map/unmap。冷/热首绘、长显隐和输入到“正确匹配行”绘出分别用 measure-gtk.py、stress-visibility.py、measure-search-frame.py；均不冒充物理键盘和显示器测量。
