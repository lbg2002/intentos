#![forbid(unsafe_code)]
//! On-demand Ubuntu recent-file metadata, independent of the file-content index.
//! XBEL is application-reported history, not proof of successful opens or file existence.
//! This module never stats, reads or resolves candidate paths.
use crate::core::IntentOsCore;
use crate::memory_hub::long_term_habits::{classify_file_category, compute_frecency_score};
use crate::memory_hub::schema_and_db::{
    LongTermFileHabit, MemoryHubDb, is_sensitive_credential_path,
};
use crate::resource::scan_guard::MountGuard;
use chrono::{DateTime, Local, NaiveDate, TimeZone, Utc};
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::HashMap;
use std::os::unix::fs::MetadataExt;
use std::path::{Component, Path, PathBuf};

const SOURCE_LIMIT: usize = 8 * 1024 * 1024;
const RETURN_LIMIT: usize = 50;
const ROOT_LIMIT: usize = 32;
const PATH_LIMIT: usize = 4096;

#[derive(Default, Deserialize)]
struct RecentPolicy {
    #[serde(default)]
    recent_file_history_enabled: bool,
    #[serde(default)]
    recent_file_history_all_local: bool,
    #[serde(default)]
    recent_file_history_roots: Vec<String>,
}

#[derive(Default, Deserialize)]
struct PolicyEnvelope {
    #[serde(default)]
    memory_config: RecentPolicy,
    #[serde(default)]
    resources_config: SensitiveRoots,
    #[serde(default)]
    brain: SensitiveRoots,
}
#[derive(Default, Deserialize)]
struct SensitiveRoots {
    #[serde(default)]
    sensitive_directories: Vec<String>,
}
struct HistoryAccess<'a> {
    core: &'a IntentOsCore,
    mounts: MountGuard,
    enabled: bool,
    all_local: bool,
    roots: Vec<PathBuf>,
    sensitive: Vec<PathBuf>,
}

fn checked_absolute(raw: &str) -> Option<PathBuf> {
    if raw.len() > PATH_LIMIT || raw.chars().any(|c| c.is_control()) {
        return None;
    }
    let p = PathBuf::from(raw);
    // Reject dot/dotdot even where Path::components would normalize them.
    if !p.is_absolute() || raw.split('/').any(|s| matches!(s, "." | "..")) {
        return None;
    }
    Some(p)
}

fn ordinary_path(core: &IntentOsCore, p: &Path) -> bool {
    let Some(raw) = p.to_str() else {
        return false;
    };
    if checked_absolute(raw).is_none()
        || core.fs_engine.is_forbidden(p)
        || is_sensitive_credential_path(raw)
        || p.starts_with("/etc")
        || p.starts_with("/proc")
        || p.starts_with("/sys")
        || p.starts_with("/dev")
        || p.starts_with("/root")
    {
        return false;
    }
    !p.components().any(|c| match c {
        Component::Normal(name) => {
            let s = name.to_string_lossy();
            let lc = s.to_ascii_lowercase();
            s.starts_with('.')
                || matches!(
                    lc.as_str(),
                    "cookies"
                        | "login data"
                        | "credentials"
                        | "secrets"
                        | "token"
                        | "tokens"
                        | "keyrings"
                        | "node_modules"
                )
        }
        _ => false,
    })
}

fn owned_regular(meta: &std::fs::Metadata) -> bool {
    meta.is_file() && meta.uid() == rustix::process::getuid().as_raw() && meta.mode() & 0o022 == 0
}

impl<'a> HistoryAccess<'a> {
    fn load(core: &'a IntentOsCore) -> Self {
        let mounts = MountGuard::current();
        let cfg = mounts
            .read_regular_verified(
                &core.paths.config_dir.join("domains.json"),
                2 * 1024 * 1024,
                owned_regular,
            )
            .and_then(|raw| serde_json::from_str::<PolicyEnvelope>(&raw).ok())
            .unwrap_or_default();
        let home = std::env::var_os("HOME").map(PathBuf::from);
        let roots = cfg
            .memory_config
            .recent_file_history_roots
            .iter()
            .take(ROOT_LIMIT)
            .filter_map(|r| checked_absolute(r))
            .filter(|r| {
                r != Path::new("/")
                    && !home.as_ref().is_some_and(|h| h.starts_with(r))
                    && ordinary_path(core, r)
            })
            .collect();
        let sensitive = cfg
            .resources_config
            .sensitive_directories
            .iter()
            .chain(cfg.brain.sensitive_directories.iter())
            .filter_map(|p| checked_absolute(p))
            .collect();
        Self {
            core,
            mounts,
            enabled: cfg.memory_config.recent_file_history_enabled,
            all_local: cfg.memory_config.recent_file_history_all_local,
            roots,
            sensitive,
        }
    }
    fn allowed(&self, path: &Path) -> bool {
        self.enabled
            && self.path_safe(path)
            && (self.all_local
                || self
                    .roots
                    .iter()
                    .any(|r| path.starts_with(r) && self.mounts.same_mount(r, path)))
    }
    fn path_safe(&self, path: &Path) -> bool {
        ordinary_path(self.core, path)
            && self.mounts.known_local(path)
            && !self.sensitive.iter().any(|p| path.starts_with(p))
    }
    fn configured(&self) -> bool {
        self.enabled && (self.all_local || !self.roots.is_empty())
    }
}

/// Validate newly entered roots without reading directory contents or traversing mounts.
pub fn validate_recent_roots(core: &IntentOsCore, roots: &[String]) -> anyhow::Result<()> {
    anyhow::ensure!(
        roots.len() <= ROOT_LIMIT,
        "最近打开元数据最多允许32个指定目录"
    );
    let home = std::env::var_os("HOME").map(PathBuf::from);
    let access = HistoryAccess::load(core);
    for raw in roots {
        let p = checked_absolute(raw)
            .ok_or_else(|| anyhow::anyhow!("最近打开元数据目录必须是绝对路径且无路径跳转"))?;
        anyhow::ensure!(
            p != Path::new("/")
                && !home.as_ref().is_some_and(|h| h.starts_with(&p))
                && access.path_safe(&p),
            "请选择已知本地、非敏感的具体目录；不能是系统根、整个主目录或未知/远程挂载"
        );
    }
    Ok(())
}

/// Existing document/index results still require their own content-authorized scope.
/// No recently-opened permission expands that scope. Pure lexical prefilter; callers
/// performing file IO must continue to use the broker/picker safe descriptor.
pub struct ContentMetadataAccess<'a>(HistoryAccess<'a>, Vec<PathBuf>);
impl<'a> ContentMetadataAccess<'a> {
    pub fn new(core: &'a IntentOsCore) -> Self {
        let roots = core.live_configs.lock().ok().map(|g| {
            g.0.authorized_directories.iter().filter_map(|r| checked_absolute(r)).collect()
        }).unwrap_or_default();
        Self(HistoryAccess::load(core), roots)
    }
    pub fn allowed(&self, path: &Path) -> bool {
        self.0.path_safe(path)
            && self.1.iter().any(|r| {
                r != Path::new("/") && path.starts_with(r) && self.0.mounts.same_mount(r, path)
            })
            && self.0.core.fs_engine.authorized_roots().iter().any(|r| {
                r != Path::new("/") && path.starts_with(r) && self.0.mounts.same_mount(r, path)
            })
    }
}
pub fn content_metadata_allowed(core: &IntentOsCore, path: &Path) -> bool {
    ContentMetadataAccess::new(core).allowed(path)
}

pub(crate) fn default_xbel_path_for(core: &IntentOsCore) -> PathBuf {
    // For both standard XDG and isolated fixtures, IntentOS's data_dir is a
    // child of the relevant source root. Respect XDG_DATA_HOME.
    core.paths
        .data_dir
        .parent()
        .unwrap_or(&core.paths.data_dir)
        .join("recently-used.xbel")
}

fn decode_file_href(raw: &str) -> Option<PathBuf> {
    let encoded = raw
        .strip_prefix("file://localhost/")
        .map(|s| format!("/{s}"))
        .or_else(|| raw.strip_prefix("file:///").map(|s| format!("/{s}")))?;
    if encoded.contains('?') || encoded.contains('#') {
        return None;
    }
    let decoded = urlencoding::decode(&encoded).ok()?;
    checked_absolute(&decoded)
}

#[derive(Clone)]
struct FileRecord {
    path: PathBuf,
    title: String,
    category: String,
    epoch: i64,
    timestamp: String,
    source: &'static str,
    recorded_count: u64,
}

fn timestamp(raw: &str) -> Option<DateTime<Utc>> {
    DateTime::parse_from_rfc3339(raw)
        .ok()
        .map(|dt| dt.with_timezone(&Utc))
        .filter(|dt| dt.timestamp() > 0 && *dt <= Utc::now() + chrono::Duration::minutes(5))
}

fn parse_records(raw: &str, access: &HistoryAccess) -> anyhow::Result<Vec<FileRecord>> {
    let options = roxmltree::ParsingOptions {
        allow_dtd: false,
        nodes_limit: 200_000,
        ..Default::default()
    };
    let doc = roxmltree::Document::parse_with_options(raw, options)
        .map_err(|_| anyhow::anyhow!("Ubuntu 最近使用记录格式无效"))?;
    anyhow::ensure!(
        doc.root_element().tag_name().name() == "xbel",
        "Ubuntu 最近使用记录格式无效"
    );
    let mut found: HashMap<PathBuf, FileRecord> = HashMap::new();
    for node in doc
        .root_element()
        .children()
        .filter(|n| n.has_tag_name("bookmark"))
    {
        // GTK private bookmarks must not be provided to downstream models.
        if node
            .descendants()
            .any(|n| n.is_element() && n.tag_name().name() == "private")
        {
            continue;
        }
        let Some(path) = node.attribute("href").and_then(decode_file_href) else {
            continue;
        };
        if !access.allowed(&path) {
            continue;
        }
        let Some(title) = path.file_name().and_then(|v| v.to_str()).map(str::to_owned) else {
            continue;
        };
        let mime = node
            .descendants()
            .find(|n| n.is_element() && n.tag_name().name() == "mime-type")
            .and_then(|n| n.attribute("type"))
            .unwrap_or("");
        if mime == "inode/directory" {
            continue;
        }
        let visited = node.attribute("visited").and_then(timestamp);
        let mut latest_app = None;
        let mut recorded_count = 0u64;
        for application in node
            .descendants()
            .filter(|n| n.is_element() && n.tag_name().name() == "application")
        {
            let count = application
                .attribute("count")
                .and_then(|s| s.parse::<u64>().ok())
                .unwrap_or(0);
            if count == 0 {
                continue;
            }
            recorded_count = recorded_count.saturating_add(count);
            if let Some(dt) = application.attribute("modified").and_then(timestamp) {
                latest_app = latest_app.max(Some(dt));
            }
        }
        // visited is the explicit visit time; app.modified is an application usage
        // record. A bare bookmark "modified" is not a visit. An added-only record
        // can be shown, explicitly labelled recorded rather than verified opened.
        let (dt, source) = if let Some(dt) = visited {
            (dt, "ubuntu_xbel_visit")
        } else if let Some(dt) = latest_app.or_else(|| node.attribute("added").and_then(timestamp))
        {
            (dt, "ubuntu_xbel_recorded")
        } else {
            continue;
        };
        let record = FileRecord {
            path: path.clone(),
            title,
            category: classify_file_category(path.to_str().unwrap_or(""), mime).into(),
            epoch: dt.timestamp(),
            timestamp: dt.to_rfc3339(),
            source,
            recorded_count,
        };
        found
            .entry(path)
            .and_modify(|old| {
                if record.epoch > old.epoch {
                    let max_count = old.recorded_count.max(record.recorded_count);
                    *old = record.clone();
                    old.recorded_count = max_count;
                } else {
                    old.recorded_count = old.recorded_count.max(record.recorded_count);
                }
            })
            .or_insert(record);
    }
    let mut records: Vec<_> = found.into_values().collect();
    records.sort_by(|a, b| b.epoch.cmp(&a.epoch).then_with(|| a.path.cmp(&b.path)));
    Ok(records)
}
fn read_records(access: &HistoryAccess) -> anyhow::Result<Vec<FileRecord>> {
    let path = default_xbel_path_for(access.core);
    let raw = access
        .mounts
        .read_regular_verified(&path, SOURCE_LIMIT, owned_regular)
        .ok_or_else(|| anyhow::anyhow!("Ubuntu 最近使用记录不存在、超过上限或无法安全读取"))?;
    parse_records(&raw, access)
}
fn temporal_boundary(value: &Value, key: &str) -> anyhow::Result<Option<i64>> {
    let Some(raw) = value.get(key).filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    let raw = raw
        .as_str()
        .ok_or_else(|| anyhow::anyhow!("日期必须是RFC3339或YYYY-MM-DD"))?;
    if let Ok(dt) = DateTime::parse_from_rfc3339(raw) {
        return Ok(Some(dt.timestamp()));
    }
    let date = NaiveDate::parse_from_str(raw, "%Y-%m-%d")?;
    let dt = Local
        .from_local_datetime(&date.and_hms_opt(0, 0, 0).unwrap())
        .earliest()
        .ok_or_else(|| anyhow::anyhow!("本地日期无法转换"))?;
    Ok(Some(dt.timestamp()))
}
fn response(status: &str, files: Vec<Value>, truncated: bool) -> Value {
    json!({"ok": true,"status":status,"count":files.len(),"files":files,
        "matches_truncated":truncated,"may_be_incomplete":true,
        "source":"ubuntu_xbel","contents_read":false,"verified_open":false,
        "note":"仅系统最近使用元数据；不证明文件仍存在、已真正打开或可读取。文件读取和打开仍须原有授权与审批。"})
}
pub fn query_recently_opened_files(
    core: &IntentOsCore,
    args: &Value,
    standard: bool,
) -> anyhow::Result<Value> {
    if !standard {
        return Ok(response("privacy_blocked", vec![], false));
    }
    let access = HistoryAccess::load(core);
    if !access.enabled {
        return Ok(response("disabled", vec![], false));
    }
    if !access.configured() {
        return Ok(response("no_scope", vec![], false));
    }
    let category = args
        .get("category")
        .and_then(Value::as_str)
        .unwrap_or("all")
        .trim()
        .to_ascii_lowercase();
    anyhow::ensure!(
        matches!(
            category.as_str(),
            "all"
                | "pdf"
                | "word"
                | "document"
                | "spreadsheet"
                | "presentation"
                | "markdown"
                | "code"
                | "image"
                | "audio"
                | "video"
                | "archive"
                | "package"
                | "other"
        ),
        "未知的文件类型筛选"
    );
    let q = args
        .get("query")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_lowercase();
    anyhow::ensure!(q.len() <= 512, "检索词过长");
    let after = temporal_boundary(args, "opened_after")?;
    let before = temporal_boundary(args, "opened_before")?;
    anyhow::ensure!(
        !(after.zip(before).is_some_and(|(a, b)| a >= b)),
        "日期范围必须有效"
    );
    let scope = args
        .get("scope_path")
        .filter(|v| !v.is_null())
        .map(|v| {
            v.as_str()
                .and_then(checked_absolute)
                .ok_or_else(|| anyhow::anyhow!("无效的目录筛选"))
        })
        .transpose()?;
    // Scope is a filter only; it can never authorize new history metadata.
    let limit = args
        .get("limit")
        .and_then(Value::as_u64)
        .unwrap_or(10)
        .clamp(1, RETURN_LIMIT as u64) as usize;
    let Ok(records) = read_records(&access) else {
        return Ok(response("unavailable", vec![], false));
    };
    let matches: Vec<_> = records
        .into_iter()
        .filter(|r| {
            (category == "all"
                || category == r.category
                || (category == "document"
                    && matches!(
                        r.category.as_str(),
                        "pdf" | "word" | "spreadsheet" | "presentation" | "markdown"
                    )))
                && after.is_none_or(|ts| r.epoch >= ts)
                && before.is_none_or(|ts| r.epoch < ts)
                && scope.as_ref().is_none_or(|p| r.path.starts_with(p))
                && (q.is_empty() || r.title.to_lowercase().contains(&q))
        })
        .take(limit + 1)
        .collect();
    let truncated = matches.len() > limit;
    let files=matches.into_iter().take(limit).map(|r| json!({"path":r.path,"title":r.title,"category":r.category,"last_recorded_at":r.timestamp,"source":r.source})).collect::<Vec<_>>();
    Ok(response(
        if files.is_empty() { "empty" } else { "ok" },
        files,
        truncated,
    ))
}

/// High-frequency file ranking is based on current, authorized source records only.
/// The old cache includes mentions, scans, and unverified launches, so it is kept
/// on disk for compatibility but is not promoted to true opening history.
pub fn query_frequent_files_scoped(
    core: &IntentOsCore,
    _db: &MemoryHubDb,
    query: Option<&str>,
    category: Option<&str>,
    limit: usize,
) -> anyhow::Result<Vec<LongTermFileHabit>> {
    let access = HistoryAccess::load(core);
    if !access.configured() {
        return Ok(vec![]);
    }
    let Ok(records) = read_records(&access) else {
        return Ok(vec![]);
    };
    let q = query.map(|q| q.trim().to_lowercase()).unwrap_or_default();
    let now = Utc::now().timestamp();
    let mut rows: Vec<_> = records
        .into_iter()
        .filter(|r| r.recorded_count > 0)
        .filter(|r| {
            category
                .is_none_or(|c| c.eq_ignore_ascii_case("all") || r.category.eq_ignore_ascii_case(c))
        })
        .filter(|r| {
            q.is_empty()
                || r.title.to_lowercase().contains(&q)
                || r.category == q
                || crate::resource::to_pinyin_pair(&r.title).0.contains(&q)
        })
        .map(|r| LongTermFileHabit {
            path: r.path.to_string_lossy().into_owned(),
            title: r.title,
            open_count: r.recorded_count,
            xbel_count: r.recorded_count,
            intentos_count: 0,
            last_used_at: r.timestamp,
            last_used_epoch: r.epoch,
            preferred_apps: vec![],
            category: r.category,
            mime_type: String::new(),
            exists_on_disk: false,
            frecency_score: compute_frecency_score(r.recorded_count, r.epoch, now, true),
        })
        .collect();
    rows.sort_by(|a, b| {
        b.frecency_score
            .total_cmp(&a.frecency_score)
            .then_with(|| b.last_used_epoch.cmp(&a.last_used_epoch))
            .then_with(|| a.path.cmp(&b.path))
    });
    rows.truncate(limit.clamp(1, RETURN_LIMIT));
    Ok(rows)
}
