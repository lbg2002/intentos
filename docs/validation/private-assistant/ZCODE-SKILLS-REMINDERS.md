# 私人智能体 · 可移植 Skill 与本地通知型提醒

本轮独立基线 75c99a6。安全边界：不尝试取得个人聊天、模型凭据、私人 ZCode 配置或其他程序的授权；不修改用户实际桌面、默认技能、模型或旧自动化规则。

## 官方 ZCode 实证

- [官方开源仓库 zai-org/ZCode](https://github.com/zai-org/ZCode) 内含 apps/zcode-cli 的 Agent/CLI 源码与运行时；[Skills 官方使用文档](https://github.com/zai-org/ZCode/blob/main/apps/zcode-cli/docs/usage/08-skills.md)说明技能发现范围、启用状态及运行工具权限；[指令与 Memory](https://github.com/zai-org/ZCode/blob/main/apps/zcode-cli/docs/usage/11-memory.md)区分项目指令、已有记忆读取、自动提取。[桌面 Memory](https://zcode.z.ai/cn/docs/memory)主要面向项目知识，不等同于系统级个人事实库；后台提取可能增加模型消耗。[桌面定时任务](https://zcode.z.ai/cn/docs/automations)说明上游产品功能，但不能因此假定本机 CLI 暴露可供 IntentOS 调用的排程 API。
- R7000 的 /usr/bin/zcode 是桌面启动器；实际独立 CLI 为 Node.js 加载 /opt/ZCode/resources/glm/zcode.cjs。本机真实版本 **0.18.4**，bundle SHA256 9241ffb15cec3daeea518936fe6ce9d64fb9963b51b9c6c9f006a3773eeb0f31。与官方最新 main 文档分别记录，不声称两者完全相同。实际帮助有 skills、app-server、commands、resume、--memory-bench、--mode 及工具屏蔽选项；未调用任何提示词、模型、认证或账号命令。普通 headless 默认 yolo，不是安全隔离，plan/guarded 也不能替代系统沙箱。
- 实际私有 HOME/XDG、PID、无网络 bwrap，用仅含合成项目的 .zcode/skills 目录运行 skills list --json：共发现 21 条（含上游自带技能），诊断 0；本项目的 intentos-local-context **真实出现一次、scope=project、source=zcode**。技能 SHA256 024dc6a41379a73bda1b71769123083c3b0322aeb3d492860942ef935f714505。可复现脚本 scripts/test-zcode-local-skill.sh。用户若希望在另一独立 ZCode 项目使用，需明确复制该静态 SKILL.md 至该项目 .zcode/skills/intentos-local-context/ 后执行同版本 discovery 校验；不改用户 ~/.zcode 配置，不导入任何私有 Memory/AGENTS.md。
- 新技能同样是 IntentOS 已有 skills/builtin 注册格式，使用明确允许的原有只读记忆工具（若当前会话实际存在且用户授予范围），不包含命令、自动执行步骤或新权限。没有工具就说明，不猜测或改道。并非已证明后台模型会正确调用技能；不假装验证过记忆提取、ZCode 定时任务或原生桌面控制。

## 提醒入口与边界

设置 → 自动化 → 本地提醒（原生 GTK，需点击刷新；状态、名称和 UTC/local time 只在本地视图中读取）。新建明确填写未来时间及重复间隔、选择通知途径并二次确认；可暂停、恢复、取消、标记已读、删除已结束的规则。未接到守护进程或状态不允许时报错。另有实际终端入口：
- intentosctl reminder list
- intentosctl reminder create "明天核对实验结果" --at 2026-12-26T09:00:00+08:00 --confirm （日期只是使用方法示例，不自动安排用户任务）
- 可选 --repeat-minutes N（1–44640，固定分钟间隔而非 cron 或自然语言时区推断），--channel desktop|island；不传 --confirm 拒绝。CLI 显示生成的稳定请求 UUID；连接失败时可以原 --id 重试而不产生另一规则。
- intentosctl reminder pause|resume|cancel|ack|delete <ID> --confirm。只在真实 daemon 运行时操作；不能让嵌入 CLI 暗登记一个永远不触发的提醒。

**与既有架构整合：** 私有 execution_hub RPC，使用同一 state.db 的 local_reminders_v1 专用表和 SQLite 原子操作，留不含私人标题的审计 ID。原 DriveScheduler 的目录匹配和 cron 目前只是 dry-run，不把旧默认启用字段误当作用户的新定时授权。没有复制已有任务引擎、上下文/模型路由。永久规则必须显式建；无痕与临时只读会话中的提醒读写拒绝；不接受脚本、工作流或额外执行参数。此轮只提供时间到期事件；未开启目录监听或模型任务后台执行。原对话任务完成通知保留既有机制。

**资源及故障行为：** 同一 daemon 启动一个轻量等待任务。无待到期规则则只等待 Notify，零空闲轮询、零额外守护进程；有规则时仅等待最早的绝对 realtime timerfd 或用户修改事件（时钟跳变重新读取截止时间）。同库单调度进程锁阻止另一 daemon 把活跃发送误当作崩溃。每次到期先事务记录尝试开始，再发送固定泛状态提示，发送后只写 accepted/unavailable/unknown，不宣称用户看见；创建/暂停/取消等本地更改后即时唤醒。一次到期只能尝试一次；崩溃中断或未知结果持久标注、重启不盲重发。重复提醒跨停机只合并一次，随后排下一个未来时间，不补发全部。取消时已在途的本地纯通知可能出现，后续停止。

**通知安全：** 标准 Freedesktop 通知默认，仅发送泛提示“IntentOS 有一项到期提醒”；灵动岛通道需用户主动选择，沿用 Liquid Shell AgentActivity（即 liquid-ctl notify 的已有 D-Bus 协议）固定短 TTL、泛标题，先核验 session bus 已有唯一服务持有者，不尝试启动扩展、授予权限或改配置，拒绝/超时记录本地状态，不偷偷切供应商或改用额外弹窗。标题/文件路径/任务详细信息/模型内容均不出通知；接收方可屏蔽或锁屏隐藏。没有物理用户桌面上的签名确认、弹窗截屏或耗电实测，不把伪 D-Bus 服务器当作真实灵动岛验收。


## 实测验收与复现

- 实际编译 intentosd、intentosctl 成功。运行 /usr/bin/python3 scripts/test-private-reminders.py /绝对/target/debug：真实 CLI、真实 daemon、真实 SQLite、真正私有 D-Bus 方法（合成 Notifications 和 LiquidShell 服务），完全隔离 HOME、PID、IPC、网络与用户会话。首次隔离测试总线无法查询宿主 AppArmor，改为仅在该一次性合成总线内使用独立测试配置，未改变宿主 AppArmor/真实 D-Bus 权限。实测登记需确认、无规则查询不建提醒表、同请求 ID 幂等、到期前暂停无通知、恢复后一次送达、已读、重启无重放、重复后推进未来时间、取消删除、跨私有数据库的模擬发送中断恢复、灵动岛拒绝不转发到系统通知，私人标题未出现在 D-Bus 请求中。
- 本轮通知验证为真实协议/合成接收端，不代表实体 GNOME/灵动岛最终呈现、日常低功耗或锁屏表现已经验收。日常桌面与 ZCode 实际用户模型授权没有改变。
- 最终重测：新版 Skill 发现 21 条、0 诊断、项目技能唯一；独立提醒链路全部 PASS，并通过真实私有 RPC 拒绝 strict_isolated、ephemeral_read_only、未知隐私值以及混入执行命令的非法提醒参数。未读取或修改真实设置、聊天数据或真实通知服务。

## PA-04 随问实际选择与交付证据

普通随问会把与当前用户问题匹配的内置技能正文，放入 CLI/HTTP 共用的系统上下文；无关、无痕、临时只读回合不放。明确记住、遗忘或确定性最近文件查询仍优先在本机处理，不因技能存在而发给模型。该公共静态说明随 daemon 编译，只选定这一份受审版本；不从用户 HOME、当前目录或登记表中加载同名文件，不递归扫描或新增空闲进程。聊天模式不允许工具；工具模式仅允许宿主本轮实际暴露并通过既有策略的工具。技能不负责给记忆、历史或正文授权。

复测 R7000 实装 ZCode CLI 0.18.4：`scripts/test-zcode-local-skill.sh` 在私有 HOME/离线发现 21 个技能，0 诊断，目标 ID 唯一、scope=project、source=zcode。该实测仅验证上游格式兼容；不会修改用户的 ZCode 项目。

集成源码 `7c2e490` 单独离线编译后执行 `scripts/qc-validation/test-active-local-skill.sh /绝对路径/intentosd`。真正的随问 RPC → daemon → 合成 HTTP 及沙箱 ZCode 两种路径均通过：匹配请求的完整静态正文逐字出现；纯聊天与有工具请求的边界正确；无关请求、严格隐私和临时只读请求不注入；同名伪技能不进入请求；核心重启后依然生效。HTTP 用无外网命名空间和环回 fixture；CLI 守护进程从空环境与临时 HOME/XDG/base 启动，仅发现本次指定的合成 CLI，子进程仍经过真实生产 bwrap。双层 bwrap 在本机被拒绝时也验证了“无法完成，不改道或执行本机动作”；未改宿主安全策略。没有使用任何真实账号，不把模型质量、上游自动记忆或并不存在的原生 ZCode 权限接口计入验收。
