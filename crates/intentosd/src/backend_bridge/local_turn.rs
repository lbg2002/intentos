#![forbid(unsafe_code)]
//! Direct user-authored local operations. No model, foreign skill, broad scan or replay cache.
use super::providers_cli::scrub_text_secrets;
use crate::core::IntentOsCore;
use crate::runtime::SessionState;
use crate::security_guard::{PrivacySessionPolicy, SensitiveDataGuard};
use serde_json::{Value, json};

pub(super) fn respond(
    core: &IntentOsCore,
    text: &str,
    turn_id: &str,
    session: &SessionState,
    privacy: PrivacySessionPolicy,
    allow_broker_tools: bool,
    cancelled: bool,
) -> anyhow::Result<Option<Value>> {
    // A direct history question can be answered locally even without an online model.
    // Never cache a private list in a reusable turn receipt or future prompt.
    if let Some(args) = crate::memory_hub::recent_chat::query(text) {
        let (message, status) = if !allow_broker_tools {
            (
                "此会话为仅对话模式，未查询系统最近文件。".to_owned(),
                "chat_only".to_owned(),
            )
        } else {
            let data = crate::memory_hub::recent_files::query_recently_opened_files(
                core,
                &args,
                privacy == PrivacySessionPolicy::Standard,
            )?;
            (
                crate::memory_hub::recent_chat::render(&data),
                data["status"].as_str().unwrap_or("unavailable").to_owned(),
            )
        };
        let served=matches!(status.as_str(),"ok"|"empty");
        let response = json!({"turn_id":turn_id,"session_id":session.session_id,"status":if served {"completed"}else{"failed"},"request_status":"finished","task_status":if served {"succeeded"}else{"failed"},"backend_used":"local-recent-history","model_used":"","reply_markdown":message,"reply":message,"trace_dots":[],"memory_hits":[],"history_status":status,"pending_approval":null,"privacy_policy":privacy});
        return Ok(Some(response));
    }

    // Explicit direct-user memory commands are local transactions, before any
    // provider discovery, outbound model call, or generic tool execution.
    if let Some(query) = crate::memory_identity::local_scope_query(text) {
        let (ok,msg) = if privacy != PrivacySessionPolicy::Standard || cancelled {
            (false, "当前隐私会话或已取消的回合不读取长期记忆。".to_string())
        } else {
            match core.state_db.local_memory_page(&query) {
                Err(_) => (false,"未能查询本机记忆，请检查项目名称或本机存储。".to_string()),
                Ok(rows) if rows.is_empty() => (true,"本机没有保存此范围内的记忆。".to_string()),
                Ok(rows) => {
                    let mut lines = Vec::new();
                    for (id,subject,value) in rows.iter().take(8) {
                        let mut preview:String = value.chars().take(200).collect();
                        if value.chars().count()>200 { preview.push('…'); }
                        let kind = if crate::memory_identity::protected_slot(subject) { "当前" } else if crate::memory_identity::legacy_slot_note(subject,value) { "旧备注，非当前字段" } else { "备注" };
                        lines.push(format!("〔{kind}〕{preview}（{id}）"));
                    }
                    if rows.len()>8 { lines.push("仅展示最近8条；其余未删除。".to_string()); }
                    (true,lines.join("\n"))
                }
            }
        };
        return Ok(Some(json!({"turn_id":turn_id,"session_id":session.session_id,"status":if ok{"completed"}else{"failed"},
            "request_status":"finished","task_status":if ok{"succeeded"}else{"failed"},"backend_used":"local-memory",
            "model_used":"","reply_markdown":msg,"reply":msg,"trace_dots":[],"memory_hits":[],
            "memory_operation":{"action":"local_scoped_lookup","verified":ok},"pending_approval":null,"privacy_policy":privacy})));
    }
    if let Some(fields) = crate::memory_identity::local_identity_query(text) {
        let (ok, message) = if privacy != PrivacySessionPolicy::Standard {
            (false, "当前隐私会话不读取已保存的身份。".to_owned())
        } else {
            // Read only fields actually requested, never load the arbitrary most
            // recent 100 preference bodies to answer a single identity question.
            let read = (|| -> anyhow::Result<Vec<String>> {
                let mut facts=Vec::new();
                for &key in fields {
                    let rows=core.state_db.local_memory_page(&crate::memory_identity::ScopedLookup::Field(key.into()))?;
                    if let Some((_,_,value))=rows.first() {
                        let preview:String=value.chars().take(200).collect();
                        let suffix=if value.chars().count()>200 {"…"} else {""};
                        let label=match key { "user.name"=>"你的称呼","user.identity"=>"你的身份","user.occupation"=>"你的职业","assistant.name"=>"我的称呼",_=>"我的角色" };
                        facts.push(format!("{label}：{preview}{suffix}"));
                    } else if key=="user.name" && core.state_db.has_legacy_name_note()? {
                        facts.push("尚未确认当前称呼。可说「查看旧版称呼备注」在本机审阅，再用「记住我叫……」采用。".into());
                    }
                }
                Ok(facts)
            })();
            match read {
                Ok(facts) => {
                    (
                        true,
                        if facts.is_empty() {
                            "本机还没有保存这项身份信息。".into()
                        } else {
                            facts.join("；")
                        },
                    )
                }
                Err(_) => (false, "本机记忆读取失败，没有向模型查询。".into()),
            }
        };
        // No raw identity in ordinary conversation history or model inputs.
        let response = json!({"turn_id":turn_id,"session_id":session.session_id,"status":if ok{"completed"}else{"failed"},
            "request_status":"finished","task_status":if ok{"succeeded"}else{"failed"},"backend_used":"local-memory",
            "model_used":"","reply_markdown":message,"reply":message,"trace_dots":[],"memory_hits":[],
            "memory_operation":{"action":"local_identity_lookup","verified":ok},"pending_approval":null,"privacy_policy":privacy});
        return Ok(Some(response));
    }
    let memory_command = crate::memory_identity::forget_command(text).or_else(|| {
        let raw = crate::memory_identity::remember_fact(text)?;
        Some(
            crate::memory_identity::classify_command(text, raw).map(|(subject, value)| {
                // Preserve mature file association parsing without authorizing any launch.
                if let Some(crate::router::RoutedIntent::SaveExplicitMemory { subject, value }) =
                    core.router.try_route_explicit_memory(text)
                {
                    return crate::memory_identity::MemoryCommand::Remember { subject, value };
                }
                crate::memory_identity::MemoryCommand::Remember { subject, value }
            }),
        )
    });
    if let Some(command) = memory_command {
        let result = if !privacy.allows_memory_write() {
            Err(anyhow::anyhow!(
                "隐私或只读会话禁止写入/删除长期记忆。请在普通会话明确发起。"
            ))
        } else if cancelled {
            Err(anyhow::anyhow!("回合已取消，未写入记忆。"))
        } else {
            command.and_then(|command|{
                match command {
                    crate::memory_identity::MemoryCommand::Remember{subject,value}=>{
                        let config=crate::config_center::store::read_memory_config(core)?;
                        anyhow::ensure!(config.auto_save_explicit_preferences,"自动保存显式偏好/事实已关闭，请在设置中手动保存。");
                        let id=core.state_db.save_explicit_memory_for_turn(&subject,&value,turn_id,&session.session_id)?;
                        Ok((format!("已保存长期记忆：{} = {}（可在设置中审阅、修改或遗忘）",subject,value),json!({"action":"remember","id":id,"subject":subject,"value":value,"verified":true})))
                    }
                    crate::memory_identity::MemoryCommand::Forget{target}=>{
                        let deleted=core.state_db.delete_memory_for_turn(&target,turn_id,&session.session_id)?;
                        anyhow::ensure!(deleted,"未找到这条有效长期记忆，没有删除其他记录。");
                        Ok((format!("已遗忘指定长期记忆：{}。聊天历史未被删除。",target),json!({"action":"forget","subject_or_id":target,"verified":true})))
                    }
                }
            })
        };
        let (ok, message, evidence) = match result {
            Ok((message, evidence)) => (true, message, evidence),
            Err(error) => (
                false,
                SensitiveDataGuard::redact_text(&scrub_text_secrets(&error.to_string())).0,
                Value::Null,
            ),
        };
        // The receipt is already durable in the memory transaction. Do not
        // duplicate either the command or response into the model's session
        // history / long-term chat retriever. UI receives its local receipt.
        let response = json!({"turn_id":turn_id,"session_id":session.session_id,"status":if ok{"completed"}else{"failed"},"request_status":"finished","task_status":if ok{"succeeded"}else{"failed"},"backend_used":"local-memory","model_used":"","reply_markdown":message,"reply":message,"trace_dots":[],"memory_hits":[],"memory_operation":evidence,"pending_approval":null,"privacy_policy":privacy});
        return Ok(Some(response));
    }

    Ok(None)
}
