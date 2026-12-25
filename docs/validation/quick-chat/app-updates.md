# 应用内更新（安全检查、校验下载与安装交接）

独立设置模块 `desktop/settings/intentos_update.py`，只响应用户主动操作，不轮询、不启动服务。只查询固定仓库 HTTPS latest Release，404 为暂无可读取正式发行；草稿、预览、未知标签/安装身份/渠道、降级或同版本不下载。DEB 依据实际 dpkg 已安装身份、精确版本与架构判断；同时存在用户版/DEB、源码候选或非精确 SemVer 版本不能假装自己是旧正式版。现有用户安装器无正式归档发布契约及安装期运行任务原子保护，本版不自动安装 ZIP/脚本、不隐式 sudo、不切换安装渠道。用户版仍可主动检查官方正式发行，显示发行页及目前不能比较的原因。

DEB 更新实际下载前，应由用户确认；重新查询时发行版、文件名、SHA256 或当前安装状态变化则拒绝。每个文件只接受固定仓库 tag 下的精确资产；最多一次 HTTPS 固定 GitHub CDN 重定向；校验 SHA256SUMS 的唯一条目及可用的 GitHub asset.digest，完整大小/上限/超时/取消/磁盘空间有界，验证失败不保留部分文件。另核对 DEB 包名/架构/版本。校验完成后交给用户独立安装，由系统安装器决定是否安装。不会调用包管理器来执行安装、停止正在运行的任务或服务、也不更改任何审批/权限；必须在所有任务及待审批结束、关闭软件之后由用户独立进行。SHA256 基于固定 HTTPS 官方来源，不是数字签名或独立 GPG 证明。DEB 元数据检查不是 APK/DEB 内容安全认证。未实现下载归档的自动执行。

验收：2026-12-25 lbg 匿名 GET 固定 `https://api.github.com/repos/lbg2002/intentos/releases/latest` 实际 HTTP 404，因此本机真实发行下载/升级不可测，不下载未知包。离线三组合同测试使用合成数据（不是发行物）；覆盖草稿/预览、旧版/渠道、错误资产、错误 URL、校验与包身份不符、用户取消、先检查后变化和部分文件清理。命令 `/usr/bin/python3 scripts/test-intentos-update.py -v`。没有读取个人 GitHub token 或执行未知程序。

## 用户包渠道

正式用户包名称固定为 `intentos_X.Y.Z_(amd64|arm64)_user.tar.gz`，根目录与去掉 .tar.gz 的文件名完全一致。包内附 `intentos-release.json`，字段 `version_base`（严格 X.Y.Z）、`version`（正式包等于 base）、`channel`（release）、`source_commit`（完整 40 字节十六进制 Git SHA）与 `arch`（amd64/arm64）。包应包含完整独立安装工程，至少需要 `bin/intentosd`、`bin/intentosctl`、`desktop/settings/intentos-settings.py`、`scripts/install-user.py`；校验清单 `SHA256SUMS` 位于同一正式 release。候选包记录相同字段，channel=candidate，version=base+qc.提交前12字符，比较以 base 为严格下界。候选 0.1.0+qc.* 只接受严格高于 0.1.0 的正式版；不降级也不同号覆盖。缺标识不猜测。经验证的本地安装器将标识写入对应 revision，rollback 仍使用对应原版本。

用户包不自动解包或执行。下载之后只读检查 tar 布局、来源/版本/架构标识、普通文件、无危险链接和特殊对象、不接受异常路径/过大归档；由用户在所有任务和审批结束后按照正式 release 的安全手动安装说明操作。无可验证的官方资产时不尝试访问其他地址。
