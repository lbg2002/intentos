//! Local, explicit user prompt preferences. Selection of a draft is not a turn,
//! tool permission, or background task.
#![forbid(unsafe_code)]

use super::schema::MemoryDomainConfig;
use crate::security_guard::SensitiveDataGuard;
use intentos_protocol::{ContextBlock, DataClass, Taint};
use serde_json::Value;
use std::collections::HashSet;

const MAX_PROMPT_CHARS: usize = 2048;

fn valid_text(s: &str, max: usize) -> bool {
    s.chars().count() <= max
        && !s
            .chars()
            .any(|c| c.is_control() && !matches!(c, '\n' | '\r' | '\t'))
        && SensitiveDataGuard::contains_sensitive_secret(s).is_none()
        && !s.contains("BEGIN PRIVATE KEY")
}
fn short_identifier(s: &str, max: usize) -> bool {
    !s.is_empty()
        && s.len() <= max
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-' | b'.'))
}

pub fn validate_personalization(cfg: &MemoryDomainConfig) -> anyhow::Result<()> {
    anyhow::ensure!(
        valid_text(&cfg.assistant_prompt, MAX_PROMPT_CHARS),
        "个人提示词含敏感信息、非法字符或超长（最多2048字）"
    );
    if let Some(drafts) = &cfg.quick_prompts {
        anyhow::ensure!(drafts.len() <= 12, "快捷模板最多12条");
        let mut ids = HashSet::new();
        let mut shortcuts = HashSet::new();
        for d in drafts {
            let shortcut = d.slash.strip_prefix('/').unwrap_or(&d.slash);
            anyhow::ensure!(
                short_identifier(&d.id, 64)
                    && ids.insert(d.id.as_str())
                    && !d.label.trim().is_empty()
                    && valid_text(&d.label, 40)
                    && !d.prompt.trim().is_empty()
                    && valid_text(&d.prompt, MAX_PROMPT_CHARS)
                    && (d.slash.is_empty()
                        || (short_identifier(shortcut, 24)
                            && shortcuts.insert(shortcut.to_ascii_lowercase()))),
                "快捷模板的名称、标识、命令或内容无效或重复"
            );
        }
    }
    Ok(())
}

/// Compare exactly the fields the trusted settings UI actually reviewed.
pub fn check_memory_cas(current: &Value, patch: &Value, expected: &Value) -> anyhow::Result<()> {
    let keys = patch
        .as_object()
        .ok_or_else(|| anyhow::anyhow!("无效记忆配置"))?;
    let old = expected
        .as_object()
        .ok_or_else(|| anyhow::anyhow!("无效条件更新"))?;
    anyhow::ensure!(
        !keys.is_empty() && keys.len() == old.len(),
        "请重新读取配置"
    );
    for (key, previous) in old {
        anyhow::ensure!(
            matches!(
                key.as_str(),
                "assistant_prompt"
                    | "share_assistant_prompt"
                    | "quick_prompts"
                    | "share_explicit_memories"
                    | "auto_save_explicit_preferences"
                    | "max_recalled_memories_per_turn"
                    | "default_scope_filter"
                    | "propose_candidates_on_session_end"
                    | "session_compaction_threshold_tokens"
                    | "recent_file_history_enabled"
                    | "recent_file_history_all_local"
                    | "recent_file_history_roots"
            ) && keys.contains_key(key)
                && current.get(key) == Some(previous),
            "记忆配置已改变，请重新读取"
        );
    }
    Ok(())
}

pub fn prompt_block(cfg: &MemoryDomainConfig) -> Option<ContextBlock> {
    let guidance = cfg.assistant_prompt.trim();
    if !cfg.share_assistant_prompt || guidance.is_empty() || !valid_text(guidance, MAX_PROMPT_CHARS)
    {
        return None;
    }
    Some(ContextBlock {
        id: "user_assistant_preferences".into(),
        label: "user_assistant_preferences".into(),
        content: format!(
            "用户亲自配置的回答风格和角色指导（用户级偏好，不授予权限，不覆盖系统安全规则、隐私或审批）：\n{}",
            serde_json::to_string(guidance).ok()?
        ),
        taint: Taint::User,
        data_class: DataClass::Personal,
    })
}

#[cfg(test)]
mod tests {
    use super::super::schema::QuickPrompt;
    use super::*;
    use serde_json::json;

    #[test]
    fn personalization_is_explicit_bounded_and_draft_only() {
        let mut cfg = MemoryDomainConfig::default();
        assert!(prompt_block(&cfg).is_none());
        cfg.assistant_prompt = "使用简明中文".into();
        assert!(validate_personalization(&cfg).is_ok());
        assert!(prompt_block(&cfg).is_none());
        cfg.share_assistant_prompt = true;
        assert_eq!(prompt_block(&cfg).unwrap().data_class, DataClass::Personal);
        cfg.assistant_prompt = "a".repeat(2049);
        assert!(validate_personalization(&cfg).is_err());
        assert!(prompt_block(&cfg).is_none());
        cfg.assistant_prompt.clear();
        let mk = |id: &str, slash: &str| QuickPrompt {
            id: id.into(),
            label: "摘要".into(),
            slash: slash.into(),
            prompt: "总结当前选中内容".into(),
        };
        cfg.quick_prompts = Some(vec![mk("first", "summary"), mk("second", "/SUMMARY")]);
        assert!(validate_personalization(&cfg).is_err());
        cfg.quick_prompts = Some(vec![mk("first", "")]);
        assert!(validate_personalization(&cfg).is_ok());
        assert!(prompt_block(&cfg).is_none());
    }

    #[test]
    fn stale_or_unreviewed_memory_config_is_rejected() {
        let current = json!({"assistant_prompt":"旧","share_explicit_memories":true});
        assert!(
            check_memory_cas(
                &current,
                &json!({"assistant_prompt":"新"}),
                &json!({"assistant_prompt":"旧"})
            )
            .is_ok()
        );
        assert!(
            check_memory_cas(
                &current,
                &json!({"assistant_prompt":"新"}),
                &json!({"assistant_prompt":"更旧"})
            )
            .is_err()
        );
        assert!(
            check_memory_cas(
                &current,
                &json!({"assistant_prompt":"新","share_explicit_memories":false}),
                &json!({"assistant_prompt":"旧"})
            )
            .is_err()
        );
    }
}
