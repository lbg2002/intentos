//! Independent, private-UI only Quick Chat application picker. Index once, dispatch once.
//! Browsing never starts a scanner, worker, model, timer or subprocess. An expired
//! snapshot cannot be replayed, even after a daemon restart.
use crate::broker::BrokerDispatchOutcome;
use crate::core::IntentOsCore;
use crate::db::IndexDb;
use anyhow::{Result, bail};
use intentos_protocol::{CapabilityCall, ExecutionStatus, InvocationOrigin, UiRpcResponse};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use uuid::Uuid;

const TTL: Duration = Duration::from_secs(120);
const LIMIT: usize = 4096;
const RECEIPTS: usize = 512;

#[derive(Clone, Serialize)]
struct Entry {
    desktop_id: String,
    name: String,
    generic_name: String,
    aliases: String,
    pinyin_full: String,
    pinyin_init: String,
    source: &'static str,
    #[serde(skip)]
    file: FileIdentity,
}

#[derive(Clone, PartialEq, Eq)]
pub(crate) struct FileIdentity {
    pub(crate) path: PathBuf,
    dev: u64,
    ino: u64,
    len: u64,
    sec: i64,
    ns: i64,
}
impl FileIdentity {
    fn read(path: &Path, desktop_id: &str) -> Option<Self> {
        Self::read_guarded(
            path,
            desktop_id,
            &crate::resource::scan_guard::MountGuard::current(),
        )
    }
    fn read_guarded(
        path: &Path,
        desktop_id: &str,
        mounts: &crate::resource::scan_guard::MountGuard,
    ) -> Option<Self> {
        // Never accept a path from the client. Only a concrete indexed .desktop
        // entry (not a synthetic catalog seed) may be displayed or dispatched.
        if !path.is_absolute()
            || path.file_name()?.to_str()? != desktop_id
            || !desktop_id.ends_with(".desktop")
            || desktop_id.contains(['/', '\0'])
            || !path
                .ancestors()
                .any(|p| p.file_name().is_some_and(|s| s == "applications"))
        {
            return None;
        }
        // Same guarded local metadata as the installed-app index: no FUSE,
        // no symlink ancestors, no stale canonicalize on a moved desktop entry.
        let m = mounts.metadata(path)?;
        (m.is_file() && m.len() <= 1024 * 1024).then(|| Self {
            path: path.into(),
            dev: m.dev(),
            ino: m.ino(),
            len: m.len(),
            sec: m.ctime(),
            ns: m.ctime_nsec(),
        })
    }
    pub(crate) fn current(&self, id: &str) -> bool {
        Self::read(&self.path, id).as_ref() == Some(self)
    }
}
fn installed_roots() -> Vec<PathBuf> {
    let mut dirs: Vec<PathBuf> = [
        "/usr/share/applications",
        "/usr/local/share/applications",
        "/var/lib/flatpak/exports/share/applications",
        "/var/lib/snapd/desktop/applications",
    ]
    .iter()
    .map(PathBuf::from)
    .collect();
    if let Some(h) = std::env::var_os("HOME") {
        dirs.push(PathBuf::from(h).join(".local/share/applications"));
    }
    if let Some(h) = std::env::var_os("XDG_DATA_HOME")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
    {
        dirs.push(h.join("applications"));
    }
    dirs
}
fn load_catalog(db: &IndexDb, roots: &[PathBuf]) -> Result<Vec<Entry>> {
    let conn = db
        .conn
        .lock()
        .map_err(|_| anyhow::anyhow!("应用目录不可用"))?;
    let mut stmt=conn.prepare("SELECT app_id,name,generic_name,aliases,pinyin_full,pinyin_init,source FROM apps ORDER BY app_id LIMIT ?")?;
    let rows = stmt
        .query_map([LIMIT + 1], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, String>(2)?,
                r.get::<_, String>(3)?,
                r.get::<_, String>(4)?,
                r.get::<_, String>(5)?,
                r.get::<_, String>(6)?,
            ))
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    drop(stmt);
    drop(conn);
    if rows.len() > LIMIT {
        bail!("应用目录超过上限，未截断结果；请使用原启动器")
    }
    let mounts = crate::resource::scan_guard::MountGuard::current();
    Ok(rows
        .into_iter()
        .filter_map(
            |(desktop_id, name, generic_name, aliases, pinyin_full, pinyin_init, path)| {
                if !roots
                    .iter()
                    .any(|dir| Some(dir.as_path()) == Path::new(&path).parent())
                {
                    return None;
                }
                let file = FileIdentity::read_guarded(Path::new(&path), &desktop_id, &mounts)?;
                let source = if path.contains("/flatpak/") {
                    "Flatpak"
                } else if path.contains("/snap") {
                    "Snap"
                } else if path.starts_with("/usr/") {
                    "系统"
                } else {
                    "本机"
                };
                Some(Entry {
                    desktop_id,
                    name,
                    generic_name,
                    aliases,
                    pinyin_full,
                    pinyin_init,
                    source,
                    file,
                })
            },
        )
        .collect())
}
struct Snapshot {
    epoch: Uuid,
    since: Instant,
    rows: Vec<Entry>,
    by_id: HashMap<String, usize>,
    receipts: HashMap<Uuid, (String, Value)>,
    dispatched: HashSet<Uuid>,
}
#[derive(Default)]
pub(crate) struct Picker(Mutex<Option<Snapshot>>);
impl Picker {
    fn snapshot(&self, db: &IndexDb) -> Result<Value> {
        self.snapshot_at(db, &installed_roots())
    }
    fn snapshot_at(&self, db: &IndexDb, roots: &[PathBuf]) -> Result<Value> {
        let mut guard = self.0.lock().map_err(|_| anyhow::anyhow!("候选不可用"))?;
        if guard.as_ref().is_none_or(|s| s.since.elapsed() >= TTL) {
            let rows = load_catalog(db, roots)?;
            let by_id = rows
                .iter()
                .enumerate()
                .map(|(i, r)| (r.desktop_id.clone(), i))
                .collect();
            *guard = Some(Snapshot {
                epoch: Uuid::new_v4(),
                since: Instant::now(),
                rows,
                by_id,
                receipts: HashMap::new(),
                dispatched: HashSet::new(),
            });
        }
        let s = guard.as_ref().unwrap();
        Ok(
            json!({"epoch":s.epoch,"apps":s.rows,"valid_ms":TTL.saturating_sub(s.since.elapsed()).as_millis()}),
        )
    }
    fn reserve(&self, p: &Launch) -> Result<Option<Value>> {
        let mut guard = self.0.lock().map_err(|_| anyhow::anyhow!("候选不可用"))?;
        let s = guard
            .as_mut()
            .filter(|s| s.epoch == p.epoch && s.since.elapsed() < TTL)
            .ok_or_else(|| anyhow::anyhow!("候选已过期，请刷新后重新选择"))?;
        if let Some((id, v)) = s.receipts.get(&p.request_id) {
            if id != &p.desktop_id {
                bail!("请求身份与原选择不符")
            }
            return Ok(Some(v.clone()));
        }
        if s.receipts.len() >= RECEIPTS {
            bail!("请求过多，请稍后刷新目录")
        }
        if !s.by_id.contains_key(&p.desktop_id) {
            bail!("未在本次目录中选择该应用")
        }
        s.receipts.insert(
            p.request_id,
            (
                p.desktop_id.clone(),
                state("pending", "已受理，未核验", p.request_id),
            ),
        );
        Ok(None)
    }
    pub(crate) fn selection(&self, req: &str, id: &str) -> Option<FileIdentity> {
        let req = Uuid::parse_str(req).ok()?;
        let mut g = self.0.lock().ok()?;
        let s = g.as_mut()?;
        let (reserved, v) = s.receipts.get(&req)?;
        if reserved != id
            || v["status"] != "pending"
            || s.since.elapsed() >= TTL
            || !s.dispatched.insert(req)
        {
            return None;
        }
        Some(s.rows[*s.by_id.get(id)?].file.clone())
    }
    fn status(&self, p: &Status) -> Value {
        self.0
            .lock()
            .ok()
            .and_then(|g| {
                g.as_ref()
                    .filter(|s| s.epoch == p.epoch)
                    .and_then(|s| s.receipts.get(&p.request_id))
                    .map(|(_, v)| v.clone())
            })
            .unwrap_or_else(|| state("unknown", "无本次记录；不重发", p.request_id))
    }
}
fn state(k: &str, m: &str, id: Uuid) -> Value {
    json!({"status":k,"message":m,"request_id":id})
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Launch {
    epoch: Uuid,
    desktop_id: String,
    request_id: Uuid,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Status {
    epoch: Uuid,
    request_id: Uuid,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Empty {}
#[derive(Deserialize)]
#[serde(tag = "method", content = "params")]
enum Request {
    #[serde(rename = "quick_chat_catalog")]
    Catalog(Empty),
    #[serde(rename = "quick_chat_launch")]
    Launch(Launch),
    #[serde(rename = "quick_chat_launch_status")]
    Status(Status),
}
#[derive(Deserialize)]
struct Envelope {
    id: String,
    #[serde(flatten)]
    request: Request,
}

pub(crate) async fn private_request(core: &Arc<IntentOsCore>, raw: &str) -> Option<UiRpcResponse> {
    let env: Envelope = serde_json::from_str(raw).ok()?;
    let result = match env.request {
        Request::Catalog(_) => {
            let core = core.clone();
            tokio::task::spawn_blocking(move || {
                if !core.resources.app_catalog_ready() {
                    bail!("应用目录正在准备，请稍后重新选择");
                }
                core.quick_chat.snapshot(&core.index_db)
            })
            .await
            .map_err(anyhow::Error::from)
            .and_then(|v| v)
        }
        Request::Status(p) => Ok(core.quick_chat.status(&p)),
        Request::Launch(p) => launch(core, p).await,
    };
    Some(match result {
        Ok(v) => UiRpcResponse {
            id: env.id,
            ok: true,
            result: Some(v),
            error: None,
        },
        Err(e) => UiRpcResponse {
            id: env.id,
            ok: false,
            result: None,
            error: Some(e.to_string()),
        },
    })
}
async fn launch(core: &IntentOsCore, p: Launch) -> Result<Value> {
    match core.quick_chat.reserve(&p) {
        Ok(Some(v)) => return Ok(v),
        Err(e) => return Ok(state("denied", &e.to_string(), p.request_id)),
        _ => {}
    }
    // Re-read the live core policy (not the UI's cached preference) after reserving.
    // A strict-mode change between selecting and confirming must remain fail-closed.
    if !matches!(
        core.policy.security_mode().as_str(),
        "balanced" | "developer"
    ) {
        let denied = state(
            "denied",
            "当前安全模式不允许直接启动，请使用原审批入口",
            p.request_id,
        );
        if let Ok(mut g) = core.quick_chat.0.lock()
            && let Some(s) = g.as_mut().filter(|s| s.epoch == p.epoch)
            && let Some(r) = s.receipts.get_mut(&p.request_id)
        {
            r.1 = denied.clone()
        }
        return Ok(denied);
    }
    let id = p.request_id.to_string();
    let call = CapabilityCall {
        request_id: id.clone(),
        task_id: format!("qc_launch_{id}"),
        capability_id: "app.launch".into(),
        origin: InvocationOrigin::UserExplicit,
        arguments: json!({"app_id":p.desktop_id}),
        taints: vec![],
    };
    let v = match core.broker.dispatch(&call).await {
        Ok(BrokerDispatchOutcome::Executed(r)) => state(
            match r.status {
                ExecutionStatus::RequestedUnverified => "requested_unverified",
                ExecutionStatus::Timeout => "unknown",
                ExecutionStatus::Denied => "denied",
                _ => "failed",
            },
            &r.message,
            p.request_id,
        ),
        Ok(BrokerDispatchOutcome::RequiresApproval(pa)) => {
            core.policy.deny_and_remove(&pa.approval_id);
            state(
                "denied",
                "策略要求单独审批；未启动，请从原审批入口发起",
                p.request_id,
            )
        }
        Ok(BrokerDispatchOutcome::Denied { reason }) => state("denied", &reason, p.request_id),
        Err(_) => state("unknown", "无法核实派发状态；不重发", p.request_id),
    };
    if let Ok(mut g) = core.quick_chat.0.lock()
        && let Some(s) = g.as_mut().filter(|s| s.epoch == p.epoch)
        && let Some(r) = s.receipts.get_mut(&p.request_id)
    {
        r.1 = v.clone()
    }
    Ok(v)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn setup() -> (tempfile::TempDir, IndexDb, Picker, PathBuf, Uuid) {
        let t = tempfile::tempdir().unwrap();
        let dir = t.path().join("applications");
        std::fs::create_dir(&dir).unwrap();
        let f = dir.join("safe.desktop");
        std::fs::write(
            &f,
            "[Desktop Entry]\nType=Application\nName=Fixture\nExec=/usr/bin/true\n",
        )
        .unwrap();
        let db = IndexDb::open_or_rebuild(&t.path().join("index.db")).unwrap();
        db.conn.lock().unwrap().execute("INSERT INTO apps(app_id,name,exec_cmd,source) VALUES ('safe.desktop','Fixture','private',?1),('seed.desktop','Seed','private','catalog')",[f.to_str().unwrap()]).unwrap();
        let picker = Picker::default();
        let view = picker.snapshot_at(&db, &[dir]).unwrap();
        assert_eq!(view["apps"].as_array().unwrap().len(), 1);
        assert!(
            !view.to_string().contains("private")
                && !view.to_string().contains(f.to_str().unwrap())
        );
        let epoch = Uuid::parse_str(view["epoch"].as_str().unwrap()).unwrap();
        (t, db, picker, f, epoch)
    }
    #[test]
    fn explicit_identity_and_at_most_once() {
        let (_t, _db, p, _f, epoch) = setup();
        let req = Launch {
            epoch,
            request_id: Uuid::new_v4(),
            desktop_id: "safe.desktop".into(),
        };
        assert!(p.reserve(&req).unwrap().is_none());
        assert_eq!(p.reserve(&req).unwrap().unwrap()["status"], "pending");
        let other = Launch {
            desktop_id: "other.desktop".into(),
            ..req
        };
        assert!(p.reserve(&other).is_err());
        assert!(
            p.selection(&other.request_id.to_string(), "other.desktop")
                .is_none()
        );
    }
    #[test]
    fn since_replaced_deleted_and_expired() {
        let (_t, db, p, f, epoch) = setup();
        let req = Launch {
            epoch,
            request_id: Uuid::new_v4(),
            desktop_id: "safe.desktop".into(),
        };
        p.reserve(&req).unwrap();
        let sel = p
            .selection(&req.request_id.to_string(), &req.desktop_id)
            .unwrap();
        assert!(sel.current(&req.desktop_id));
        assert!(
            p.selection(&req.request_id.to_string(), &req.desktop_id)
                .is_none()
        );
        std::fs::write(&f, "changed").unwrap();
        assert!(!sel.current(&req.desktop_id));
        std::fs::remove_file(f).unwrap();
        assert!(!sel.current(&req.desktop_id));
        p.0.lock().unwrap().as_mut().unwrap().since = Instant::now() - TTL;
        assert!(p.reserve(&req).is_err());
        assert_ne!(p.snapshot(&db).unwrap()["epoch"], epoch.to_string());
        assert_eq!(
            p.status(&Status {
                epoch,
                request_id: req.request_id
            })["status"],
            "unknown"
        );
    }
    #[test]
    fn private_params_do_not_accept_exec_path_or_preapproval() {
        let (_t, _db, p, _f, epoch) = setup();
        let request_id = Uuid::new_v4();
        let base = json!({"epoch":epoch,"request_id":request_id,"desktop_id":"safe.desktop"});
        for key in ["exec", "path", "approved", "new_window", "extra_dirs"] {
            let mut extra = base.clone();
            extra[key] = json!(true);
            assert!(serde_json::from_value::<Launch>(extra).is_err());
        }
        let req = Launch {
            epoch,
            request_id,
            desktop_id: "safe".into(),
        };
        assert!(p.reserve(&req).is_err());
    }
}
