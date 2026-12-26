# 旧悬浮窗不退出，只换新版核心（2026-12-25）

**已在 R7000 隔离 Wayland 会话验证可以保留原窗口/原进程/其未发草稿。** 此测试不是对用户实际草稿的读取或对其当前任务状态的判断，也不等于旧窗口的实现在线变成了新窗口。

1. 以已打包的 d60b0051ee756075c96d4edbea663b00aca61011 悬窗、同版本 daemon 启动。核对旧包内 launcher 与旧检出字节相同。
2. 在真实 GTK 输入框写入合成、**不发送**的草稿；把窗口设为隐藏，不退出该进程。停止测试旧 daemon，更换成同一测试库和 socket 上的最终 27e44e86807a daemon（SHA256 0a40d1d866a4721e9e0d94cdcb97eafa7f2e558429754271c5acc0cb5ada085a）。只触及临时 profile，未操作用户桌面。
3. 旧窗口仍在时，另外运行新版原生 Settings 的同源测试：13 页显示；记忆增改与过期写拒绝、分享开关与个人提示模板持久化；提醒取消确认不建任务，确认/暂停/恢复/删除后从新 daemon 查回。
4. 返回同一仍隐藏的 GTK 对象和 PID，确认原草稿逐字保留，再显示该窗。经可见控件实际发送：记住合成姓名 → 新会话 → 查回 → 遗忘 → 再新会话 → 证实不再记得。再次新建会话，查询“最近打开的 PDF”，得到合成 XBEL 中打开过但磁盘旧 mtime 的文件；未打开且有较新 mtime 的对照不出现。
5. 完整程序退出码 0。诊断首次把合成 XBEL 放在常规 HOME，而 daemon 使用显式 --base-dir，窗口如实显示“暂时无法安全读取”而非捏造或空列表；纠正为测试 base 的 XBEL 后通过。使用真 GTK 控件和自动触发事件，无物理按键、用户个人文件、外网或模型账户。

**迁移边界**：新核心中的私人记忆、确定性最近查询可马上从旧窗口使用；新设置程序独立运行。旧前端不包含新增个性化斜杠模板候选、Ctrl+Shift+P 新选择器及较新的提示缓存/按需读取实现。想用这些前端功能，应先自行保留或发送草稿，等旧应用进程自然退出后重新打开，或在下次正常登录后使用。不需要强杀进程、强制注销或重启 GNOME；简单隐藏窗口不会更新进程。真实用户切换前仍需核实无活动任务和未决审批，不据本测试推断用户没有草稿。

## 可复现命令

在 Ubuntu GNOME/Wayland（无需连接实际图形会话），安装 bwrap、GNOME Shell、GTK4/PyGObject、D-Bus；分别保存锁定新源码、新 daemon 和原旧用户归档。从包含本测试的候选文档提交执行：

```bash
scripts/qc-validation/private-agent/mixed-launcher \
  /path/to/freeze-27e44e86807a \
  /path/to/frozen/intentosd \
  /path/to/intentos_0.1.0+qc.d60b0051ee75_amd64_user.tar.gz \
  /tmp/intentos-mixed-evidence-new
```

脚本核预先记录的四项制品指纹，创建全新权限 0700 的目录，校验源码干净，再将旧用户包解出到临时试验目录。bwrap 私有 PID/IPC/网络和 D-Bus 会话、不挂载真实 HOME、不载入用户的模型配置。请勿使用现行安装目录代替旧归档。旧用户包 SHA256 `ff5da97b2d11b2d40b7a0d0bb317b19ef5fb7796e32abb2ac0a66afb21799443`，其中旧 daemon `abba5f744d25975db7fa71799c117f13694dc798dc07c075a56353008cc78e8d`、旧 launcher `43ebfdc73ad14ce0c8431d4b2e8d5636a6afc293a20dbf0be1e0eed21d14edb3`。终验使用程序化实际 GTK 控件事件，不产生任何真实通知。仅支持这一对冻结版本；新版本需重新匹配指纹并复验。

预期输出（同一旧窗口，不会将测试草稿发送给模型）：
```text
PASS old launcher retained synthetic unsent draft, hidden and same PID across daemon replacement and parallel new Settings
PASS old launcher GUI recently opened PDF selected from synthetic XBEL, not newer-mtime unopened file
PASS actual visible GTK launcher: send explicit memory → click New conversation → retrieve → forget → New conversation → confirmed absent; no external provider configured.
```

实验输出 `provenance`、`mixed.log`、`oldcore.log`、`newcore.log`、`compositor.log` 仅为隔离测试证据。严禁用真实 HOME 或真实文件替代合成数据。脚本退出码 0 且所有 PASS 同时出现才算通过。
