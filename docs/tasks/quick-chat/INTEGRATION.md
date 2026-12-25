# 复用契约与迁移步骤

[手册](README.md) · [交互](INTERACTION.md) · [工作包](STATUS.md)

下列路径相对 IntentOS 根目录。外部源码相对[随问 0.3.14](https://github.com/lbg2002/gnome-quick-chat/tree/9b18496fd764d0d3f9d2a4cfb55062537dcff48d)。新增名称是提案，开发前按最新代码查重。

## 1. 先保留入口，再逐步拆分

| 代码落点 | 现成基础 | 本轮改动 |
| --- | --- | --- |
| [GTK 启动器](../../../desktop/gtk-fallback/intentos-launcher.py) | org.intentos.Launcher、do_activate、build_ui_onto_window、语音、权限、历史、撤销、Markdown、RPC | 保留脚本和参数，逐步拆出控制器、视图、候选模型和焦点调度。沿用 Python/GTK4，首轮不要求重写为 Rust |
| [设置中心](../../../desktop/settings/intentos-settings.py) | 11 页、--page、--inspect-app、模型、语音和快捷键冲突检测 | 新增交互分组和页面别名，保留深链。若后续按 A04 收拢成五页，旧地址映射到对应分组 |
| [配置](../../../crates/intentosd/src/config_center/mod.rs) | schema.rs、store.rs、web_and_sites.rs、域更新及导入导出 | 扩展 InteractionDomainConfig，覆盖新旧配置往返、读回、冲突及导出 |
| [应用适配](../../../crates/intentosd/src/app_adapter/mod.rs) | 分类目录、缓存、身份识别、用户口令与桌面动作 | 在目录快照上查名称、别名和拼音，复用策略与能力检查。不要新增驻留扫描器 |
| [进程入口](../../../crates/intentosd/src/main.rs)及[私有 IPC](../../../crates/intentosd/src/ipc.rs) | intentosd、ui.sock、用户身份校验、公开 D-Bus 与 Worker 通道 | GTK 继续走私有 UI 通道。公开唤起仅传显示意图，不传正文、令牌、审批或执行参数 |
| [回合引擎](../../../crates/intentosd/src/backend_bridge/mod.rs)及[协议](../../../crates/protocol/src/lib.rs) | AgentEvent、账本、去重、核验、审批和取消 | 共用任务状态，不建第二套执行引擎、聊天库、模型路由或重试队列 |
| [原 GNOME 客户端](../../../desktop/gnome-extension/extension.js)、Web、intentosctl | 兼容入口与事件语义 | 保留旧实现与回归。旧完整界面仅作传统选项，新独立路径不加载它。轻量联动只转发唤起或通知 |
| [安装脚本](../../../scripts/install-ubuntu.sh) | intentos-launcher、intentos-settings 包装器，已有复制扩展逻辑 | 分开独立安装与可选兼容组件。检查 DEB、systemd、升级、卸载及新模块、图标的安装清单 |

尽量让原入口只负责激活和装配。建议将布局无关状态归入一个会话控制器，四个视图订阅同一份状态。旧逻辑有调用者时先保留兼容包装。每次移除旧实现都要列出等价入口、差异、回归与恢复方法；无等价路径就保留。权限、执行、记忆策略留在 Rust。除已有受限 Worker 外，不因布局增加常驻进程。

## 2. 设置与升级

现有 interaction_config.default_surface_mode 由 store.rs 限定为 floating / workspace。已有 theme（system / dark / light）、ui_scale_percent（85–135）、hotkey、auto_hide_on_focus_loss、show_undo_banner_seconds、voice_asr_mode。禁止将四个新布局值写入旧字段。

建议新增可选 quick_chat_layout（launcher / classic / immersive / capsule），quick_chat_blur（auto / off），quick_chat_motion（system / reduced）。缺失布局字段时旧用户继续原行为，workspace 不能自动等同新版全屏。优先顺序为临时选择、显式持久选择、旧版行为、已验收的新装默认。无法区分首次安装和旧配置时保护旧行为。恢复原模式时清除覆盖。未知值读取可降级并保留原值，交互写入明确拒绝。

通过 call_module_rpc("config_center", "get_domain", {"domain_key":"interaction_config"}) 读取。以下为**新增字段获支持后**的局部更新示例，当前版本不能据此宣称已保存。

```json
{
  "id": "example-layout-01",
  "method": "module_rpc",
  "params": {
    "domain": "config_center",
    "action": "update_domain",
    "payload": {
      "domain_key": "interaction_config",
      "data": {"quick_chat_layout": "launcher", "quick_chat_blur": "auto"}
    }
  }
}
```

先读当前值和能力，再校验、局部写、读回核对、确认视图切换。旧 daemon 可能忽略未知字段，不能只看 ok。能力不足时保留原设置并给出说明。加载失败只撤销本次变动，不覆盖其他窗口的新配置。升级前备份受影响域，旧端可能丢弃新字段时用备份按字段恢复。快捷键注册失败仅回撤本次绑定。

## 3. 唤起、任务和资源生命周期

- 复用 Gtk.Application 单实例。建议新增 --toggle、--show 和临时布局参数。继续支持已有启动、初始文本和 --clipboard-ask。核对已有实例收到的参数，普通唤起不能顺手读取剪贴板，显式捕获先预览。外部唤起不提供自动发送与批准。
- 首选系统快捷键调用已安装的启动器，按实际能力支持快捷键门户。检查配置冲突后验证注册、重登和卸载恢复。旧热键由用户选择接管，保留旧绑定用于失败恢复。一个按键只触发一个入口。
- 同次激活合并为一次 present 和一次有效聚焦。仅在窗口已映射、激活有效、视图代次一致、用户尚未转焦时聚焦。关闭、锁屏、视图替换和销毁时释放信号与定时源。尺寸变化去重并按帧合并；发生连续重排时暂停，稳定后按最新尺寸复测，避免 set_size 与 allocation 互相驱动。
- 分离可见性、回合状态和审批状态。布局重建只递增视图代次，不能改变 turn_id、取消请求或重复写历史。旧回调不能写入新控件。隐藏时停止绘制、候选和布局工作，只保留必要的任务跟踪。锁屏隐藏正文并暂停敏感交互，解锁后复核授权。
- 首帧不等模型探测、扫描、进程或网络。同步 call_ui_rpc 只在有界后台工作中执行，回主线程先核对对象、查询代次和会话。禁止每键启动线程、重复订阅或每种布局保持一个后台服务。

## 4. 本地应用和模型回合分开处理

### 应用目录与动作

1. 复用 app_adapter.get_categorized_catalog。按需异步构建搜索快照，静态目录与运行态分离。键入只查内存索引，缓存过期合并刷新，不逐键 deep_scan_local_software 或枚举进程。
2. 候选至少携带类型、稳定身份、显示名、来源、匹配解释与查询代次。丢弃晚到结果。确认时复核 desktop_id、当前动作、安装状态与权限。口令和应用同名要求选择。
3. 追踪 app_adapter.execute_desktop_action 到路由、Broker 和 Policy 的实际链路。只通过已审计的受控入口调用。若缺检查，先补核心，客户端阶段只读列候选。禁止拼 shell 或直接解释 .desktop 的 Exec 字段。没有模型仍可搜索；核心失联不绕过授权。
4. 明确区分未发、已发待核验、已验证、部分完成和失败。每次提交只产生一个动作身份。超时不自动更换通道再发。直接启动不制造虚假聊天回合。

### 回合协议

| 时点 | 必须保留的语义 |
| --- | --- |
| 发送 | execute_chat_turn_sync → backend_bridge.send_quick_chat_turn。稳定 turn_id 绑定会话。无痕沿用 session_id 为空和隐私限制。重复按键只发一次 |
| 增量 | GTK 沿用 poll_turn_events(turn_id, since_seq, wait_ms)，现有等待 1200 ms。只在有任务时跟踪，空返回退避，Web 继续用 SSE。按回合和 seq 去重，缺口停拼，读权威回包或只读核验 |
| 绘制 | 原生尾部预览和最终正文分离。活跃段按帧更新，保留已完成段。长文本、代码和附件预览设预算，历史分页。终态后丢弃晚到事件，服务端只持久化一次 |
| 审批 | 复用 PendingApproval、_handle_inline_approval、resume_approved_turn、deny 与现有检查。绑定对象、参数、工作目录、范围和有效期。拒绝、过期、篡改、重复点击不执行。切换不叠加回调 |
| 收起 | 核查 on_window_key_pressed 中 Esc 忙时取消和 win.close 逻辑。新模式收起仅隐藏。旧有取消操作保持可达。窗口消失不等于同意审批 |
| 停止 | _abort_active_turn 当前异常可回退 stop_all。先将单任务与紧急全停拆开。单任务使用 cancel_turn 加目标身份，超时只核验该目标。全局停止保留明确、独立入口 |
| 断线与崩溃 | 重连先查原回合与账本，不重发或自动续批。正文无法恢复就标明缺失。UI 消失后核心保留任务状态。撤销绑定真实变更集，外部有修改则停止并提示 |

## 5. 旧随问功能逐项对照

| 外部随问路径 | 新归宿与保留要求 |
| --- | --- |
| extension.js、ui/dateMenuIntegration.js、ui/capsuleView.js | 独立快捷键、悬浮条、胶囊；原日期菜单与通知切换保留为传统选项。新客户端不重排 Shell 组件 |
| ui/chatPanel.js、ui/modelPicker.js、core/quickActions.js | 最近与收藏、搜索、快捷提示、斜杠命令、历史、草稿。模板只填入，不自动发送 |
| ui/messageCard.js、ui/markdownRenderer.js、core/renderScheduler.js | 流式段落、代码复制、编辑重问、继续、未读、分页、回到底部。移植测试行为，不引入 St 控件 |
| core/attachmentManager.js、contextManager.js、markdownMemory.js | 复用资源与记忆层。附件摘要、剪贴板预览、范围选择和跨后端共享重新核对授权 |
| backends/、core/backendRegistry.js、modelRouter.js | ZCode、Codex 优先复用已有桥接，补齐 DSH CLI 发现、流式、权限和取消。支持 DeepSeek 模型名不能证明 Harness 兼容。保留 Pi、API 等已有选项，不静默更换云端服务 |
| core/permissionPolicy.js、secretStore.js、ui/tracePanel.js | 模式取核心允许范围。只读不升级，不继承旧高权限、自动审批与已批准范围。轨迹保留证据与详细信息 |
| core/sessionEngine.js、sessionStore.js、paths.js | 对照最近会话、归档分页、导出、保留策略、删除、撤销与恢复。未移植的先保留原入口 |
| core/notificationPolicy.js、diagnosticsReport.js、updateManager.js | 完成、审批、失败通知去重，锁屏隐藏正文。保留诊断和更新，系统包与用户安装分开，不用扩展更新器覆盖 IntentOS |

语音、软件口令、个人记忆、权限审计和撤销等 IntentOS 独有能力也要进入清单。不能仅凭按钮名称相同就判为等价。

## 6. 迁移事务

1. **只读盘点。** 按 XDG_DATA_HOME 查找 gnome-quick-chat/sessions，缺省为 ~/.local/share/gnome-quick-chat/sessions。配置来源 org.gnome.shell.extensions.quick-chat。没有 schema 仍可预览会话。仅取允许列表，不整库导出设置、令牌、密钥和诊断原文。
2. **预检。** 参照 resolveSafeSessionPaths 检查 ID、文件类型、权限、大小、根目录边界和链接。识别 meta.json、messages.jsonl、archive.jsonl 和旧式 ID.qc.json。rewound.jsonl、corrupt.jsonl 只计数提示，不混入正文。处理截断行、热区与归档重叠、源文件变化和磁盘不足。
3. **用户选择。** 展示可导入、冲突、不可读、跳过数量和目标项目。快捷键、模型、工作区、提示、通知与保留期分别选择。旧设置不覆盖已有新值。密钥重新授权，原路径只作候选。附件失效标记，不擅自读文件。
4. **事务写入。** 先做一致性备份并验证。服务端按会话分批导入，来源、源会话 ID 和源消息 ID 建立稳定映射。无 ID 旧记录结合文件身份、序号与内容指纹。保留用户主动重复文本、角色、时间顺序和代码块。冲突显式选择。历史工具调用不可执行，不自动注入模型记忆或全局索引。
5. **核验与撤回。** 核对消息、跳过、冲突与异常总数，抽查首尾、中文、分页及时间。记录批次和目标版本，不记录正文。重复导入应无新增或仅补新记录。撤回只处理该批次未被修改的对象，已修改项列冲突保留。原目录、旧扩展和其他会话不动。验收前不自动清理旧数据。
