//! Presentation of broker outcomes. No execution or persistence.
use intentos_protocol::PendingApproval;
use serde::{Deserialize, Serialize};

/// Colored horizontal trace dot item (`20px` dot bar in Quick-Chat bubbles).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TraceDot {
    pub kind: String,
    pub color: String,
    pub title: String,
    pub detail: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub duration_ms: Option<u64>,
    pub changeset_id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub capability_id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub approval_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub pending_approval: Option<PendingApproval>,
}

impl TraceDot {
    pub fn thinking(detail: impl Into<String>) -> Self {
        Self {
            kind: "thinking".to_string(),
            color: "gray".to_string(),
            title: "深度思考".to_string(),
            detail: detail.into(),
            duration_ms: None,
            changeset_id: None,
            capability_id: None,
            approval_id: None,
            pending_approval: None,
        }
    }

    pub fn memory(title: impl Into<String>, detail: impl Into<String>) -> Self {
        Self {
            kind: "memory".to_string(),
            color: "purple".to_string(),
            title: title.into(),
            detail: detail.into(),
            duration_ms: None,
            changeset_id: None,
            capability_id: None,
            approval_id: None,
            pending_approval: None,
        }
    }

    pub fn adapter(
        title: impl Into<String>,
        detail: impl Into<String>,
        duration_ms: Option<u64>,
        changeset_id: Option<String>,
    ) -> Self {
        Self {
            kind: "adapter".to_string(),
            color: "cyan".to_string(),
            title: title.into(),
            detail: detail.into(),
            duration_ms,
            changeset_id,
            capability_id: None,
            approval_id: None,
            pending_approval: None,
        }
    }

    pub fn approval(pa: &PendingApproval) -> Self {
        Self {
            kind: "approval".to_string(),
            color: "amber".to_string(),
            title: format!("待确认: {}", pa.capability_id),
            detail: if pa.diff_preview.trim().is_empty() {
                pa.summary.clone()
            } else {
                format!("{}\n{}", pa.summary, pa.diff_preview)
            },
            duration_ms: None,
            changeset_id: None,
            capability_id: Some(pa.capability_id.clone()),
            approval_id: Some(pa.approval_id.clone()),
            pending_approval: Some(pa.clone()),
        }
    }

    pub fn approved_ok(
        capability_id: &str,
        detail: impl Into<String>,
        duration_ms: u64,
        changeset_id: Option<String>,
    ) -> Self {
        Self {
            kind: "tool_ok".to_string(),
            color: "green".to_string(),
            title: format!("✓ 已批准执行: {}", capability_id),
            detail: detail.into(),
            duration_ms: Some(duration_ms),
            changeset_id,
            capability_id: Some(capability_id.to_string()),
            approval_id: None,
            pending_approval: None,
        }
    }

    pub fn denied(capability_id: &str, detail: impl Into<String>) -> Self {
        Self {
            kind: "tool_err".to_string(),
            color: "red".to_string(),
            title: format!("✕ 用户已拒绝: {}", capability_id),
            detail: detail.into(),
            duration_ms: Some(0),
            changeset_id: None,
            capability_id: Some(capability_id.to_string()),
            approval_id: None,
            pending_approval: None,
        }
    }

    pub fn tool_ok(
        capability_id: &str,
        detail: impl Into<String>,
        duration_ms: u64,
        changeset_id: Option<String>,
    ) -> Self {
        Self {
            kind: "tool_ok".to_string(),
            color: "green".to_string(),
            title: capability_id.to_string(),
            detail: detail.into(),
            duration_ms: Some(duration_ms),
            changeset_id,
            capability_id: Some(capability_id.to_string()),
            approval_id: None,
            pending_approval: None,
        }
    }

    pub fn tool_unverified(
        capability_id: &str,
        detail: impl Into<String>,
        duration_ms: u64,
        changeset_id: Option<String>,
    ) -> Self {
        Self {
            kind: "tool_unverified".to_string(),
            color: "blue".to_string(),
            title: format!("{} · 已发送请求（待桌面响应）", capability_id),
            detail: detail.into(),
            duration_ms: Some(duration_ms),
            changeset_id,
            capability_id: Some(capability_id.to_string()),
            approval_id: None,
            pending_approval: None,
        }
    }

    pub fn tool_err(capability_id: &str, detail: impl Into<String>, duration_ms: u64) -> Self {
        Self {
            kind: "tool_err".to_string(),
            color: "red".to_string(),
            title: format!("失败: {}", capability_id),
            detail: detail.into(),
            duration_ms: Some(duration_ms),
            changeset_id: None,
            capability_id: Some(capability_id.to_string()),
            approval_id: None,
            pending_approval: None,
        }
    }
}
