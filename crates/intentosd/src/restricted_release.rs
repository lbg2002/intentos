//! Temporary release boundary while the real CLI / terminal isolation gates remain unverified.
//! Not configurable at runtime. Removing this boundary requires the actual acceptance gates.
pub const TERMINAL_DISABLED: &str =
    "安全限制：真实终端隔离尚未验收，此版本不执行 terminal.execute（含已批准命令）。";
pub const CLI_DISABLED: &str = "安全限制：真实 CLI 隔离尚未验收，此版本不启动外部 CLI（包括纯聊天、帮助探测和旧审批恢复）。可以使用已配置的 HTTP 或本机内置功能。";
pub fn cli_enabled() -> bool {
    false
}
pub fn terminal_enabled() -> bool {
    false
}
