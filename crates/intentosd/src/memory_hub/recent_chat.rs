//! Explicit local history lookups. Never converts a request to open a file into a read,
//! invokes a model, stats a candidate, or reinterprets history as content authorization.
use chrono::{Datelike, Days, Local, NaiveDate};
use regex::Regex;
use serde_json::{Value, json};
use std::sync::OnceLock;

pub(crate) fn query(text: &str) -> Option<Value> {
    query_at(text, Local::now().date_naive())
}

fn query_at(text: &str, today: NaiveDate) -> Option<Value> {
    if text.len() > 256 {
        return None;
    }
    let s = text
        .trim()
        .trim_end_matches(['？', '?', '。'])
        .to_ascii_lowercase();
    if matches!(s.as_str(), "recent files" | "recently opened files") {
        return Some(json!({"limit":10}));
    }
    static GRAMMAR: OnceLock<Regex> = OnceLock::new();
    let re=GRAMMAR.get_or_init(||Regex::new(r"^(?:请问|请)?(?:帮我|给我)?(?:列出|显示|看看|查看|查询|检索|找出|找一下|查一下)?\s*(?:我(?:的)?)?\s*(最近|今天|昨天|前天|本周|这周|上周|近七天|近7天|\d{4}-\d{2}-\d{2})\s*(?:我)?(?:打开(?:过|了)?|用过|使用过|使用)?\s*(?:的)?(?:哪些|什么|哪一个|哪个|哪份)?\s*(pdf|word|excel|pptx?|markdown|文档|表格|演示文稿|图片|照片|视频|音频|压缩包|代码)?\s*(?:文件|文档)?\s*(?:记录|列表|有哪些|是什么|是哪一个|是哪份|有哪些呢)?$").expect("constant recent-history grammar"));
    let c = re.captures(&s)?;
    // A bare time, or '昨天是什么', is not a file lookup.
    if c.get(2).is_none() && !s.contains("文件") && !s.contains("文档") {
        return None;
    }
    let category = match c.get(2).map(|m| m.as_str()) {
        Some("pdf") => "pdf",
        Some("word") => "word",
        Some("excel" | "表格") => "spreadsheet",
        Some("ppt" | "pptx" | "演示文稿") => "presentation",
        Some("markdown") => "markdown",
        Some("文档") => "document",
        Some("图片" | "照片") => "image",
        Some("视频") => "video",
        Some("音频") => "audio",
        Some("压缩包") => "archive",
        Some("代码") => "code",
        _ => "all",
    };
    let week = today.checked_sub_days(Days::new(today.weekday().num_days_from_monday() as u64))?;
    let span = match &c[1] {
        "最近" => None,
        "今天" => Some((today, today.succ_opt()?)),
        "昨天" => Some((today.pred_opt()?, today)),
        "前天" => Some((today.checked_sub_days(Days::new(2))?, today.pred_opt()?)),
        "本周" | "这周" => Some((week, today.succ_opt()?)),
        "上周" => Some((week.checked_sub_days(Days::new(7))?, week)),
        "近七天" | "近7天" => Some((today.checked_sub_days(Days::new(6))?, today.succ_opt()?)),
        other => {
            let d = NaiveDate::parse_from_str(other, "%Y-%m-%d").ok()?;
            Some((d, d.succ_opt()?))
        }
    };
    let limit = if s.contains("哪个") || s.contains("哪一个") || s.contains("哪份") {
        1
    } else {
        10
    };
    let mut args = json!({"category":category,"limit":limit});
    if let Some((start, end)) = span {
        args["opened_after"] = json!(start.to_string());
        args["opened_before"] = json!(end.to_string());
    }
    Some(args)
}

pub(crate) fn render(data: &Value) -> String {
    let rows = data["files"].as_array();
    let status = data["status"].as_str();
    if status != Some("ok") || rows.is_none() {
        return match status{
            Some("disabled"|"no_scope")=>"尚未获得最近文件记录权限。请在 IntentOS 设置 → 资源与项目 → 最近打开记录中选择授权范围。无需添加文件内容读取权限。",
            Some("privacy_blocked")=>"当前隐私会话不读取系统最近文件记录。",
            Some("empty")=>"在已授权的 Ubuntu 最近使用记录中没有找到符合条件的文件。部分应用不会登记打开记录。",
            _=>"暂时无法安全读取 Ubuntu 最近使用记录，不表示记录已清空。"
        }.into();
    }
    let mut lines = vec!["以下是 Ubuntu 应用登记的最近使用记录（未读取文件内容）：".to_owned()];
    let rows = rows.unwrap();
    for (i, row) in rows.iter().enumerate() {
        // Each field remains plain text. Do not present paths as links/actions.
        let name = row["title"].as_str().unwrap_or("");
        let duplicate = rows
            .iter()
            .filter(|r| r["title"].as_str() == Some(name))
            .count()
            > 1;
        let label = if duplicate {
            row["path"].as_str().unwrap_or(name)
        } else {
            name
        };
        let safe: String = label
            .chars()
            .filter(|c| {
                !c.is_control() && !matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}')
            })
            .flat_map(|c| {
                if "\\`*_[]()<>".contains(c) {
                    vec!['\\', c]
                } else {
                    vec![c]
                }
            })
            .collect();
        let at = row["last_recorded_at"]
            .as_str()
            .and_then(|s| chrono::DateTime::parse_from_rfc3339(s).ok())
            .map(|t| t.with_timezone(&Local).format("%Y-%m-%d %H:%M").to_string())
            .unwrap_or_else(|| "时间未知".into());
        lines.push(format!("{}. {} · {}", i + 1, safe, at));
    }
    if data["matches_truncated"] == true {
        lines.push("仅显示最新的匹配项。".into());
    }
    lines.join("\n")
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn local_calendar_queries() {
        let d = NaiveDate::from_ymd_opt(2026, 1, 1).unwrap();
        let a = query_at("请帮我查一下我昨天打开的 PDF 文件有哪些？", d).unwrap();
        assert_eq!(
            (
                a["category"].as_str(),
                a["opened_after"].as_str(),
                a["opened_before"].as_str()
            ),
            (Some("pdf"), Some("2025-12-31"), Some("2026-01-01"))
        );
        assert_eq!(
            query_at("本周打开的文档", d).unwrap()["opened_after"],
            "2025-12-29"
        );
        assert_eq!(
            query_at("我上周打开了哪些图片", d).unwrap()["opened_before"],
            "2025-12-29"
        );
        assert_eq!(query_at("最近的文件", d).unwrap()["category"], "all");
        for other in [
            "昨天",
            "昨天是什么",
            "打开昨天的PDF",
            "昨天修改的文件",
            "删除最近文件",
            "列出最近PDF并把它发给别人",
            "近7天有点困",
            "2026-02-30打开的文件",
        ] {
            assert!(query_at(other, d).is_none(), "{other}");
        }
    }
}
