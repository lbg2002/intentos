# 最终公开候选实测与制品校验

构建源码：`1138c65b517d7aae88aee80e82b7cf4a5128bebd`，Ubuntu amd64；不是主线稳定发布。两包均直接由此干净公开 checkout 离线编译的同一组 Rust 程序生成，不是用旧二进制替换版本标签。打包前限定公开源码资产；普通用户包和 DEB 均内含相同完整 SOURCE_COMMIT。

| 交付文件 | 字节 | SHA-256 |
|---|---:|---|
| intentos_0.1.0+qc.20261225_amd64.deb | 17723008 | `64a158d31223b83be0433a69ad34b46f1603684bc06aeb9a51c4e6691450c384` |
| IntentOS-QuickChat-1138c65b5-amd64.tar.gz | 23607555 | `94787f10a67056eed39521c2e575a836accf1ebfa0f14fa0cada1b50f8869351` |

全三枚二进制在两个成品中逐一摘要相同。以 SHA 生成 SOURCE_DATE_EPOCH，使用两路构建并发、磁盘临时目录，rustc 打开 `--remap-path-prefix=$BUILD_HOME=/build/user --remap-path-prefix=/tmp=/build/temp`，防止默认 panic 位置信息带入构建机路径。扫描两个成品的全部常规文件（DEB 180、tar 240）未发现所查本机 HOME 和测试路径；不是通用秘密扫描认证。完整检查结果见相邻 qa-evidence/public-1138c65b5。

- **DEB**：真实 dpkg 安装/配置→查询 installed→预置 GTK 私有RPC与脱敏入口→重装→卸载；合成偏好保留。使用隔离 namespace 和主机只读运行库，不写实际 dpkg 或加载宿主 AppArmor。
- **预编译用户包**：无 Shell 扩展，从任意 cwd 实际安装；独立 GNOME 50.1 Wayland 的已安装启动器和 12 页设置入口打开；重装、回退到先前版本、卸载均通过，不删除合成偏好。成品 tar 再次解包到另一新 HOME 后实际运行为下列测量。
- **最终包 GTK 可编辑首帧**：冷 20 次、失败 0、可编辑焦点 20，P50 / P95 / 最大 255.67 / 290.07 / 524.34 ms；热 100 次、失败 0、可编辑焦点 100，98.08 / 103.40 / 108.99 ms。
- **最终核心冷进程**：20 次从创建到首次成功 get_status，P50 / P95 / 最大 149.22 / 153.50 / 809.11 ms（合成新目录，页缓存未冲刷，不含GUI）。
- **边界**：以上是真实程序/协议/隔离桌面，不是物理键盘/输入法、真实模型、托盘第三方应用、重登录、宿主 AppArmor 或整机功率验收。环境对照、原始基线失败及不同阶段的检索/1000次显隐/10分钟采样见 [lbg 对照](qa-candidate-lbg.md) 和 [R7000 对照](qa-baseline-r7000.md)。不以样机上看不到的指标作担保。
