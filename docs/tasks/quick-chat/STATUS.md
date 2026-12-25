# 随问整合工作包与交付记录

[开发手册](README.md) · [工程契约](INTEGRATION.md) · [验收编号](ACCEPTANCE.md) · [逐包提交、证据及交付边界](../../validation/quick-chat/DELIVERY.md)

2026-12-25 初始计划。状态只表示本轮整合，不否定上游已经完成的功能。先查最新提交，已等价的部分直接补验收证据。下列依赖只约束集成，不妨碍提前写测试、做只读盘点和设计预览。

| 包 | 依赖 | 交付与边界 | 验收 | 状态 |
| --- | --- | --- | --- | --- |
| QC-00 基线与保留清单 | 无 | 两仓版本、候选补丁、已有入口、键位、配置、RPC、安装布局、合成数据、旧失败全名和基准值 | Q01、Q16 基线 | implemented_unverified |
| QC-01 独立唤起 | 00 | GTK 单实例、老进程接收新参数、显示和切换、焦点与定时源生命周期，禁用扩展仍可用 | Q02–Q04 | implemented_unverified |
| QC-02 显示偏好 | 00 | 扩展配置域和设置页，冲突检测、兼容、读回、试用及恢复。已实现模式才允许持久选择 | Q05、Q06 | implemented_unverified |
| QC-03 悬浮条与启动 | 01、02 | 静态图标、本地目录、搜索与受控启动。先完成一个真实应用，再补同名、空结果、多实例、失败和待核验 | Q03、Q07、Q08 | implemented_unverified |
| QC-04 流式问答 | 01、03 | 单回合提交、增量、终态对齐、上滚、复制、历史、继续、编辑重问、断线核验，经典模式不退化 | Q09、Q10 | implemented_unverified |
| QC-05 审批与任务 | 04 | 审批详情、拒绝、过期、撤销、单任务取消、后台核验，按 SC 已验收范围启用 | Q10–Q12 | implemented_unverified |
| QC-06 交互保留 | 02、04、05 | 更新经典浮窗，补齐沉浸和胶囊，共用控制器。传统入口显式可选。多屏、无障碍与切换保真 | Q03、Q05、Q06、Q13 | implemented_unverified |
| QC-07 后端和输入 | 00、04 | 对照 ZCode、Codex、DSH 和原有后端，覆盖模型选择、上下文、快捷提示、附件、语音、剪贴板、无痕 | Q09、Q12、Q14 | implemented_unverified |
| QC-08 数据迁移 | 00、02 | 先只读预览，后选择性导入、冲突、断点恢复和撤回，记录未知字段 | Q15 | implemented_unverified |
| QC-09 联动与低功耗 | 03、05、06 | 无扩展路径、通知、灵动岛、模糊按能力降级，性能对照和泄漏排查 | Q13、Q16 | implemented_unverified |
| QC-10 打包和切换 | 01–09 适用项 | 独立安装、兼容组件、任意目录启动、更新、卸载、回滚、文档和全量回归 | Q01–Q17 | implemented_unverified |

## 分批交付

1. 首批 QC-00 至 03。交付从干净登录到打开真实应用的事件时间线，演示失败后查询仍保留。核心动作审查未完成前只做只读候选和模拟启动。
2. 第二批 QC-04 至 06。先让同一回合在经典和悬浮界面间切换，再接全屏和胶囊。不要把全部界面一次重写。
3. 第三批 QC-07 至 10。QC-08 只读盘点可提前。遇到设备问题继续无依赖项。缩减发布范围时逐项列出未覆盖能力、旧入口和开关。

QC-00 对应 A01 和 SC-01。QC-01/10 与 A02、SC-02 共用安装证据。QC-03 对齐 SC-05/06。QC-05 对齐 SC-03/04/07/08/09。QC-09/10 对齐 A06 与 SC-10。原 SC 状态仍按其验收矩阵单独记录。

## 每包提交规则

状态取 todo、in_progress、implemented_unverified、verified、blocked。已实现但缺真机证据记 implemented_unverified，另写缺失环境。只有确实被依赖阻止才记 blocked。文档与原型不计作程序实现。

| 旧功能及来源版本 | 当前入口 | 新入口或保留位置 | 差异与降级 | 测试与证据 | 处置 |
| --- | --- | --- | --- | --- | --- |
| 示例：剪贴板提问 | --clipboard-ask | 显式快捷键或加号 | 无权限时允许手动粘贴 | Q14 待测 | 复用并补验 |

每次交付在下方追加，不覆盖前次结论。填实现提交的实际 SHA，状态证据可随下一笔文档提交补齐。

```text
工作包、日期、负责人、状态
基线 SHA、实现 SHA、依赖版本和安装方式
复用项、改动项、保留入口、未迁移差异
配置和数据变化、回退操作、恢复核验
测试编号、命令、环境层级、证据相对路径
通过 / 失败 / 跳过 / 未执行、同名旧失败、新增失败
性能样本与变化、是否允许默认启用
阻塞项、最短补测步骤、下一项
```

- QC-00：已提交候选实现/保留清单及本包证据（`docs/validation/quick-chat/`：QC-00.md、qa-baseline-r7000.md）；不据此升级原有 SC 或默认启用。

- QC-01：已提交候选实现/保留清单及本包证据（`docs/validation/quick-chat/`：QC-01-ui.md）；不据此升级原有 SC 或默认启用。

- QC-02：已提交候选实现/保留清单及本包证据（`docs/validation/quick-chat/`：QC-02-display.md）；不据此升级原有 SC 或默认启用。

- QC-03：已提交候选实现/保留清单及本包证据（`docs/validation/quick-chat/`：QC-03-core.md、QC-03-ui.md）；不据此升级原有 SC 或默认启用。

- QC-04：已提交候选实现/保留清单及本包证据（`docs/validation/quick-chat/`：QC-04.md）；不据此升级原有 SC 或默认启用。

- QC-05：已提交候选实现/保留清单及本包证据（`docs/validation/quick-chat/`：QC-05.md）；不据此升级原有 SC 或默认启用。

- QC-06：已提交候选实现/保留清单及本包证据（`docs/validation/quick-chat/`：QC-06-ui.md）；不据此升级原有 SC 或默认启用。

- QC-07：已提交候选实现/保留清单及本包证据（`docs/validation/quick-chat/`：QC-07.md）；不据此升级原有 SC 或默认启用。

- QC-08：已提交候选实现/保留清单及本包证据（`docs/validation/quick-chat/`：QC-08-migration.md）；不据此升级原有 SC 或默认启用。

- QC-09：已提交候选实现/保留清单及本包证据（`docs/validation/quick-chat/`：qa-performance.md）；不据此升级原有 SC 或默认启用。

- QC-10：已提交候选实现/保留清单及本包证据（`docs/validation/quick-chat/`：qa-install.md）；不据此升级原有 SC 或默认启用。
