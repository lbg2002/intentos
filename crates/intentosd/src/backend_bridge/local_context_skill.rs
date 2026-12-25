#![forbid(unsafe_code)]
//! Quick Chat's provider-independent selector for the audited, public built-in skill.
//! This is not a plug-in loader, permission source or a native ZCode command. No IO:
//! even a same-name skill from cwd, USER/HOME or the discovered registry must not
//! become a system instruction. Both CLI and HTTP use these same turn context blocks.
use crate::security_guard::PrivacySessionPolicy;
use intentos_protocol::{ContextBlock, DataClass, Taint};

const SKILL: &str = include_str!("../../../../skills/builtin/intentos-local-context/SKILL.md");

fn relevant(text: &str) -> bool {
    // Only the current user's short request is considered; never history, clipboard,
    // a filename, file contents, tool results or a model's proposed new action.
    if text.is_empty() || text.len() > 4096 {
        return false;
    }
    let q = text.to_lowercase();
    let has = |terms: &[&str]| terms.iter().any(|t| q.contains(t));
    has(&["本地上下文技能", "本机上下文技能", "intentos-local-context"])
        || (has(&[
            "最近", "刚才", "刚刚", "上次", "昨天", "今天", "本周", "常用", "高频",
        ]) && has(&[
            "文件",
            "文档",
            "pdf",
            "表格",
            "演示稿",
            "论文",
            "打开过",
            "打开的",
        ]))
        || has(&[
            "当前项目",
            "我选的项目",
            "我选择的项目",
            "我的项目",
            "当前工作区",
            "已授权目录",
            "我授权的目录",
            "系统最近记录",
            "系统打开历史",
            "本机应用",
            "本机软件",
            "常用软件",
            "常用的应用",
            "常用的软件",
            "我装了哪些",
            "已安装的软件",
            "我的偏好",
            "我的名字",
            "我叫什么",
            "我是谁",
            "你记得我",
            "记住的偏好",
            "我的长期记忆",
        ])
        || has(&[
            "my preferences",
            "my saved preference",
            "my name",
            "who am i",
            "my recent file",
            "recently opened",
            "current project",
            "selected workspace",
            "my installed apps",
            "my usual apps",
        ])
}

pub(super) fn select(
    user_text: &str,
    privacy: PrivacySessionPolicy,
    allow_broker_tools: bool,
) -> Option<ContextBlock> {
    if privacy != PrivacySessionPolicy::Standard || !relevant(user_text.trim()) {
        return None;
    }
    let (_, body) = SKILL.strip_prefix("---\n")?.split_once("\n---\n")?;
    let body = body.trim();
    // A malformed or unexpectedly large bundled document must never be injected.
    if body.is_empty() || body.len() > 8192 {
        return None;
    }
    let boundary = if allow_broker_tools {
        "仅在本次协议实际提供且授权时使用其中的受控工具；技能不是工具或授权。"
    } else {
        "本轮仅对话，禁止调用任何本机工具；只能解释已有证据或提示如何在本机确认。"
    };
    Some(ContextBlock {
        id: "builtin_skill_intentos_local_context".into(),
        label: "builtin_skill:intentos-local-context".into(),
        content: format!("{boundary}\n{body}"),
        taint: Taint::System,
        data_class: DataClass::Public,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn fixed_skill_is_scoped_to_matching_standard_user_turn_without_new_permissions() {
        let st = PrivacySessionPolicy::Standard;
        for q in [
            "根据我常用的软件给一点建议",
            "这个当前项目应该先记什么？",
            "列出我最近打开的 PDF",
            "summarize my recent files",
            "帮我回顾我的偏好",
        ] {
            let b = select(q, st, true).unwrap();
            assert_eq!(b.data_class, DataClass::Public);
            assert_eq!(b.taint, Taint::System);
            assert!(b.content.contains("# 本地上下文与记忆"));
            assert!(!b.content.contains("allowed_capabilities:"));
            assert!(!b.content.contains(q));
            assert!(select(q, PrivacySessionPolicy::StrictIsolated, true).is_none());
            assert!(select(q, PrivacySessionPolicy::EphemeralReadOnly, true).is_none());
            assert!(select(q, st, false).unwrap().content.contains("本轮仅对话"));
        }
        for q in [
            "",
            "最近天黑得早吗？",
            "什么是文件系统？",
            "普通问候",
            "how is the weather",
        ] {
            assert!(select(q, st, true).is_none());
        }
        assert!(select(&"当前项目".repeat(1024), st, true).is_none());
    }
}
