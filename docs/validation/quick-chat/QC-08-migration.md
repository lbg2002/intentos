# QC-08　旧随问安全导入与撤回

**状态：implemented_unverified**。固定 IntentOS 基线 `9d7ea82`；参照随问 0.3.14 的 `core/{paths,sessionEngine,sessionStore}.js`、`schemas/org.gnome.shell.extensions.quick-chat.gschema.xml`。采用数据格式和行为契约，不引入旧扩展的 Shell 控件或第二个引擎。

## 给用户：不会自动迁移

新版初次打开记忆数据库时创建隔离归档表，不扫描原目录，不变更旧设置。只有主动运行下列命令才读取选定数据。命令默认源为 `$XDG_DATA_HOME/gnome-quick-chat/sessions`，目标为 `$XDG_DATA_HOME/intentos/memory_hub.db`；无 XDG 覆盖则按标准用户数据目录。先在新版 IntentOS 正常打开一次本地历史，若库未就绪则拒绝。可显式指定 `--source` 和 `--db` 指向受控副本。不要将备份、终端输出或历史提交到仓库。

1. `intentos-quick-chat-migrate list` 只列源会话 ID 和忽略数量，**不读正文**。
2. `intentos-quick-chat-migrate preview --session 已选ID --project 自选项目ID` 只读所选旧会话，列出归档、冲突、无效、附件等数量和确认指纹；不展示正文。`--project` 是本地归档分区，不授权文件夹或更改当前项目。ID 由英文字母、数字、短横线或下划线组成。
3. 只有你同意导入选定正文，才运行 `intentos-quick-chat-migrate apply --session 已选ID --project 自选项目ID --confirm 预览指纹`。本地创建并校验 **0600 一致性数据库备份**（包含此库的原有内容）；备份保留在数据库旁；返回批次。源、目的文件身份、项目、内容或冲突变化导致指纹失效。无归档能力的旧版库、不可核实的来源和缺少脱敏组件都拒绝。
4. 打开 `intentos-settings --page interaction` → **查看已导入归档**。50 个会话/页、10 条消息/页；长消息 4096 字/段。只有选择具体条目才加载正文，不自动送模型。此页基于原生 GTK，无后台监视进程。
5. `intentos-quick-chat-migrate undo --batch 批次ID --confirm 批次ID` 只撤回本批未变记录；已编辑记录保留并报告。重复撤回无副作用。不要用整库备份盲目覆盖后续工作。
6. 旧偏好按 `hotkeys | models | project | prompts | notifications | retention` **分组选**。`preferences --group models` 只盘点有用户值的白名单键名；`preferences --group models --project demo --mode preview` 显示单组预览指纹，`--mode apply --confirm 指纹` 只保存本地**非活动候选**，`--mode review` 明确查看，批次同样可撤回。不会替换当前模型、绑定、权限、通知策略或保留期；请在新版相应设置页确认最终取值。没有旧 schema 仍可导入正文。不会整库导出 GSettings，不读取旧令牌、密码、自动审批、工作区文件或诊断日志。

## 稳定性和隐私边界

- Python 标准库 CLI + 管道式 Rust `intentos-import-redact`，使用与原生历史完全相同的 `SensitiveDataGuard`。两者安装于同一可信目录（目录不可组/世界可写，文件模式 0755），不执行任意 PATH 中的程序。旧设置可选盘点才使用系统 PyGObject。
- 来源检查限制真实目录、私有拥有者、不跟随软链、单硬链接普通文件和大小/行数预算；工作区路径只作为候选文本，附件/外部资源从不打开。归档与热区稳定 ID 重叠只计一次；无 ID 使用来源文件+序号+内容指纹，保留用户有意重复；跨文件无 ID 的相同观测可能重复，**报告冲突、拒绝自动猜测**。同 ID 不同正文、源正在变化、未经授权或无痕会话均不导入。损坏 JSONL 行计数跳过，损坏/无痕元数据拒绝整会话。rewound/corrupt 存档只计存在数；旧客户端数据未改动。工具、系统提示、思考、附件、已批准范围和未知字段不导入；保留用户/助理文本（含代码段）和可解析的 UTC 时间。未知时间标记计数，展示时采用导入时刻而非伪造源时间。
- 目标在**同一个** `memory_hub.db`，独立 `qc_archive_*` 表；不写 `chat_messages`、FTS、实体、记忆或模型路由，降级旧版也不会从常规历史检索到归档正文。给用户的本地历史视图可以分页读；使用归档 ID 发起模型回合或普通删除会直接拒绝。普通历史、模型、审批均保留既有入口。
- 每会话一个事务：失败不半写，按会话逐个重新运行即可续批；不自动循环发现或导入其他会话。文件过大（单文件 24 MiB / 单记录 2 MiB）、不可信权限、磁盘不足、重复来源内容发生冲突，要求用户提供安全且可信的快照，不自动放宽限制。冲突不自动覆盖，不提供强制覆盖开关。项目、组或额外数据源需重新选择。
- 旧会话收藏/删除策略、完整原模型路由、附件及历史工具痕迹不自动变为新系统状态。不支持在已导入只读归档直接续问。旧扩展各原入口和源会话都保留。

## 本轮可复现验收（无个人数据）

- 构建：`cargo build --locked -p intentosd --bin intentos-import-redact`。测试命令 `PATH="$PWD/target/debug:$PATH" /usr/bin/python3 scripts/test-quick-chat-migrate.py`。测试自行仅在权限 0700 的临时目录放置 CLI 和编译产物（0755）。系统需 Python sqlite3/FTS5、PyGObject、glib-compile-schemas 和 gsettings。真实 lbg 的 SQLite 运行库已安装，但缺开发链接名；允许使用私有临时链接目录，无需 sudo。
- Q15：**11/11** 个 CLI 集成场景通过。实际 SQLite（取生产 schema）、实际脱敏程序、实际指令及私有合成 GSettings keyfile：原文与代码保留、同文不同 ID、归档热区重叠、废弃支线、坏行/元信息、链接/硬链接/FIFO/大小越界、前后文件字节一致、失效预览、项目隔离、指定会话读取、不足空间拒绝、事务中途故障回滚后恢复、不变二次执行零新增、异序撤回、已改行保留、既有无关会话未删、备份可读且 0600、白名单偏好候选和撤回。
- `cargo test --locked -p intentosd --lib quick_chat_archive_is_readable_but_never_recalled_or_submitted`：**1/1** 真实本地 SQLite/RPC 测试通过。列表和分页读正确；全局历史检索零命中；上下文压缩不读取；发送回合在模型调用前拒绝；普通删除/创建不触碰归档。
- 此次没有读取用户任何旧会话、GSettings 凭据或真实项目配置；未将模拟断电或错误注入说成物理断电验收。L2 真机磁盘满、掉电与旧应用同时写入的桌面情景仍待验。未默认启用迁移。不复用旧扩展的授权或许可。
- **端到端补测：通过。** 真实运行本版 `intentosd` + 导入 CLI + 原生 GTK 设置，在私有 D-Bus、独立 HOME 和隔离 GNOME Wayland 显示器中导入 12 条合成消息。从“查看已导入归档”点进具体会话，看到第一页首条，点“下一页”后看到第 12 条并确认第一页不再显示。不是模拟 socket，也不代表用户实体桌面。复跑：先构建 `intentosd` 和 `intentos-import-redact`，再执行 `/usr/bin/python3 scripts/test-quick-chat-archive-wayland.py /绝对路径/target/debug`。

- 来源作用域：以经过无链接逐层打开的源根目录实际设备号与 inode 派生不可逆命名空间，同时绑定预览指纹、归档与消息映射；不保存或展示旧源路径。移动同一目录仍可续导，但复制出来的是另一独立来源。已测两个根中同名会话不会合并，即便最初逐字节相同也不能互用预览；撤回一个来源不影响另一个。

- 无 ID 旧记录因热区压缩迁往归档时，若位置身份变化且内容相同，不猜测相同或不同；保留原库并报来源冲突。严格隔离/临时只读 RPC 在打开数据库前即拒绝访问旧归档。写入入口为用户显式运行的本地维护命令，按会话事务操作现有库，不新增后台写服务或可供模型调用的“导入”RPC。
