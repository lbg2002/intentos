#![forbid(unsafe_code)]

//! Approval-only continuation of a typed, validated turn. No new intent is submitted here.
use super::{
    DiscoveryOptions, ExecutionStatus, IntentOsCore, PendingApproval, PrivacySessionPolicy,
    TaskStep, Utc, Value, build_denied_resume_response, extract_approval_grant_target,
    finalize_non_checkpoint_approved_turn, json, resume_persisted_checkpoint_across_restart,
    resume_suspended_checkpoint_and_finalize, supplement_approved_dir_file_search,
    take_suspended_checkpoint,
};

/// Resume or deny a paused sensitive capability turn (`backend_bridge` -> `"resume_approved_turn"`).
pub async fn resume_approved_turn_with_options(
    core: &IntentOsCore,
    payload: &Value,
    opts: &DiscoveryOptions,
) -> anyhow::Result<Value> {
    let sid = payload
        .get("session_id")
        .and_then(Value::as_str)
        .unwrap_or("");
    let private = payload["incognito"].as_bool().unwrap_or(false)
        || payload["privacy_policy"]
            .as_str()
            .is_some_and(|p| p != "standard")
        || !PrivacySessionPolicy::from_session(false, Some(sid)).allows_memory_write();
    crate::policy::with_chat_session(
        if private { "" } else { sid },
        Box::pin(resume_approved_turn_with_options_in_scope(
            core, payload, opts,
        )),
    )
    .await
}

async fn resume_approved_turn_with_options_in_scope(
    core: &IntentOsCore,
    payload: &Value,
    opts: &DiscoveryOptions,
) -> anyhow::Result<Value> {
    let approval_id = payload
        .get("approval_id")
        .and_then(|v| v.as_str())
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .ok_or_else(|| anyhow::anyhow!("resume_approved_turn 缺少 approval_id"))?
        .to_string();

    let raw_decision = payload
        .get("decision")
        .or_else(|| payload.get("mode"))
        .and_then(|v| v.as_str())
        .ok_or_else(|| anyhow::anyhow!("需要明确的审批决定"))?
        .trim()
        .to_ascii_lowercase();
    let decision = match raw_decision.as_str() {
        "approve" | "once" => "once",
        "session" => "session",
        "scope" => "scope",
        "deny" | "reject" | "cancel" => "deny",
        other => anyhow::bail!(
            "不支持的审批决策 '{}'（仅支持 once / session / scope / deny）",
            other
        ),
    };

    let req_nonce = payload
        .get("nonce")
        .and_then(|v| v.as_str())
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(String::from);
    let req_digest = payload
        .get("digest")
        .and_then(|v| v.as_str())
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(String::from);
    let ttl_minutes = payload
        .get("ttl_minutes")
        .and_then(|v| v.as_i64())
        .unwrap_or(60)
        .clamp(1, 24 * 60);

    use crate::backend_bridge::turn_checkpoint::{
        ApprovalClaim, pending_binding, validate_quick_approval,
    };
    let _claim = ApprovalClaim::start(&approval_id)?;
    if let Some((sid, pa)) = pending_binding(&approval_id) {
        validate_quick_approval(&pa, &sid, payload)?;
    } else if let Some(pa) = core.policy.peek_pending_approval(&approval_id) {
        let sid = core
            .state_db
            .get_task(&pa.task_id)?
            .and_then(|t| t.session_id)
            .unwrap_or_default();
        validate_quick_approval(&pa, &sid, payload)?;
    } else if core
        .state_db
        .get_suspended_checkpoint_row(&approval_id)?
        .is_none()
    {
        anyhow::bail!("审批不存在或已被消费；拒绝重放");
    }
    if decision != "deny" {
        crate::backend_bridge::turn_checkpoint::check_restricted_resume(core, &approval_id)?;
    }
    let mut checkpoint = take_suspended_checkpoint(&approval_id)?;
    let policy_pa = core.policy.peek_pending_approval(&approval_id);
    if checkpoint.is_none()
        && policy_pa.is_none()
        && core
            .state_db
            .get_suspended_checkpoint_row(&approval_id)?
            .is_some()
    {
        return resume_persisted_checkpoint_across_restart(core, payload, opts).await;
    }
    let pa_ref: Option<PendingApproval> = checkpoint
        .as_ref()
        .map(|c| c.pending_approval.clone())
        .or(policy_pa);

    let resume_turn_id = format!(
        "resume_{}",
        &uuid::Uuid::new_v4().simple().to_string()[..12]
    );

    if decision == "deny" {
        return build_denied_resume_response(
            core,
            payload,
            &approval_id,
            &resume_turn_id,
            pa_ref,
            checkpoint,
        );
    }

    if let Some(ref pa) = pa_ref
        && Utc::now() > pa.expires_at
    {
        let _ = core.state_db.delete_suspended_checkpoint_row(&approval_id);
        let _ = core.deny_pending_after_binding(&approval_id);
        anyhow::bail!("审批请求已过期 (expires_at={})", pa.expires_at);
    }

    if let Some(ref mut cp) = checkpoint {
        cp.effect_ledger.budget_tracker.start_active_execution();
    }

    let eff_nonce = req_nonce.ok_or_else(|| anyhow::anyhow!("缺少审批 nonce"))?;
    let eff_digest = req_digest.ok_or_else(|| anyhow::anyhow!("缺少审批摘要"))?;
    let mut approved_task = core
        .approve_task(&approval_id, &eff_nonce, &eff_digest)
        .await?;

    if matches!(decision, "session" | "scope")
        && approved_task.steps.last().is_some_and(|step| {
            step.status == ExecutionStatus::Exited
                && step.verification.state == intentos_protocol::VerificationState::Passed
        })
        && let Some((sk, sv)) = extract_approval_grant_target(None, None, pa_ref.as_ref())
        && let Some(pa) = pa_ref.as_ref()
    {
        let sid = payload["session_id"].as_str().unwrap_or("");
        core.policy
            .add_quick_chat_grant(sid, pa, &sk, &sv, ttl_minutes);
    }

    if let Some(sid) = checkpoint
        .as_ref()
        .map(|c| c.session.session_id.as_str())
        .or(approved_task.session_id.as_deref())
    {
        let _ = crate::memory_hub::remove_synthetic_approval_echo(core, sid);
    }

    let paused_args_val = checkpoint
        .as_ref()
        .map(|c| c.paused_parsed_args.clone())
        .or_else(|| pa_ref.as_ref().map(|p| p.arguments.clone()))
        .unwrap_or_else(|| json!({}));

    let mut step = approved_task
        .steps
        .last()
        .cloned()
        .unwrap_or_else(|| TaskStep {
            step_id: approval_id.clone(),
            capability_id: pa_ref
                .as_ref()
                .map(|p| p.capability_id.clone())
                .unwrap_or_else(|| "approved.capability".to_string()),
            arguments_summary: paused_args_val.to_string(),
            status: ExecutionStatus::Exited,
            verification: intentos_protocol::VerificationReport {
                state: intentos_protocol::VerificationState::Passed,
                method: "approved".to_string(),
                checks: vec!["approved".to_string()],
                details: None,
            },
            changeset_id: approved_task.changeset_ids.last().cloned(),
            message: approved_task
                .assistant_message
                .clone()
                .unwrap_or_else(|| "已批准并完成执行。".to_string()),
            data: json!({}),
            duration_ms: 1,
        });

    if step.capability_id == "file.search" {
        supplement_approved_dir_file_search(
            core,
            &paused_args_val,
            &mut step.message,
            &mut step.data,
        );
        if let Some(last_st) = approved_task.steps.last_mut() {
            last_st.message = step.message.clone();
            last_st.data = step.data.clone();
        }
    }

    if let Some(cp) = checkpoint {
        return resume_suspended_checkpoint_and_finalize(
            core,
            cp,
            opts,
            &resume_turn_id,
            &step,
            &paused_args_val,
            &approved_task.changeset_ids,
        )
        .await;
    }

    finalize_non_checkpoint_approved_turn(
        core,
        payload,
        approved_task,
        &resume_turn_id,
        &step,
        &paused_args_val,
    )
}
