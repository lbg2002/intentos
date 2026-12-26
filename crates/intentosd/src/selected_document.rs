//! An explicit, local-only, one-file disclosure to the trusted GTK viewer. These
//! private socket methods are deliberately absent from UiRpcRequest (web proxy),
//! ModuleRpc, the capability registry, model prompts, tools and local archives.
use crate::{core::IntentOsCore, resource::scan_guard::MountGuard};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::HashMap,
    fs::Metadata,
    os::unix::fs::MetadataExt,
    path::{Path, PathBuf},
    sync::{Arc, Mutex, OnceLock},
    time::{Duration, Instant},
};
use tokio::io::AsyncWriteExt;
use uuid::Uuid;
const FILE_LIMIT: usize = 4 * 1024 * 1024;
const XML_LIMIT: usize = 1024 * 1024;
const PREVIEW: usize = 6000;
const MAX_HEADINGS: usize = 64;
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Prepare {
    path: String,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Inspect {
    token: String,
    confirmed: bool,
    section: Option<String>,
}
#[derive(Default)]
pub(crate) struct Tickets(Mutex<HashMap<Uuid, Ticket>>);
impl Tickets {
    pub(crate) fn clear(&self) {
        if let Ok(mut m) = self.0.lock() {
            m.clear();
        }
    }
}
struct Ticket {
    path: PathBuf,
    stamp: Stamp,
    expires: Instant,
}
#[derive(PartialEq, Eq)]
struct Stamp {
    dev: u64,
    ino: u64,
    size: u64,
    mtime: (i64, i64),
    ctime: (i64, i64),
    uid: u32,
    mode: u32,
}
impl Stamp {
    fn get(m: &Metadata) -> Option<Self> {
        (m.is_file() && m.nlink() == 1 && m.len() <= FILE_LIMIT as u64).then_some(Self {
            dev: m.dev(),
            ino: m.ino(),
            size: m.len(),
            mtime: (m.mtime(), m.mtime_nsec()),
            ctime: (m.ctime(), m.ctime_nsec()),
            uid: m.uid(),
            mode: m.mode(),
        })
    }
}
fn denied(status: &str) -> Value {
    json!({"ok":false,"status":status,"sections":[],"preview":"","truncated":false})
}
fn allowed(core: &IntentOsCore, p: &Path) -> bool {
    // Intersect the running safe-fs scope and the CURRENT user configuration.
    // Removing a root therefore takes effect even before the next daemon restart.
    let home = std::env::var_os("HOME").map(PathBuf::from);
    let Some(roots) = core
        .live_configs
        .lock()
        .ok()
        .map(|g| g.0.authorized_directories.clone())
    else {
        return false;
    };
    roots.iter().any(|r| {
        let r = Path::new(r);
        r.is_absolute()
            && r != Path::new("/")
            && !home.as_ref().is_some_and(|h| h.starts_with(r))
            && p.starts_with(r)
            && MountGuard::current().same_mount(r, p)
    }) && crate::config_center::store::preview_policy_allows(core, p)
        && crate::memory_hub::recent_files::content_metadata_allowed(core, p)
}
fn metadata(core: &IntentOsCore, p: &Path) -> Option<Stamp> {
    if !allowed(core, p) {
        return None;
    }
    Stamp::get(&MountGuard::current().metadata(p)?)
}
fn ext(p: &Path) -> String {
    p.extension()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_ascii_lowercase()
}
fn slot() -> Option<tokio::sync::OwnedSemaphorePermit> {
    static S: OnceLock<Arc<tokio::sync::Semaphore>> = OnceLock::new();
    S.get_or_init(|| Arc::new(tokio::sync::Semaphore::new(2)))
        .clone()
        .try_acquire_owned()
        .ok()
}
pub(crate) async fn prepare(core: Arc<IntentOsCore>, q: Prepare) -> Value {
    let Some(_slot) = slot() else {
        return denied("busy");
    };
    tokio::task::spawn_blocking(move || {
        let p=PathBuf::from(q.path);
        if !matches!(ext(&p).as_str(),"txt"|"md"|"docx"){return denied("unsupported_format")}
        let Some(stamp)=metadata(&core,&p) else{return denied("outside_scope_or_unavailable")};
        let name=p.file_name().and_then(|n|n.to_str()).unwrap_or("").to_owned();
        let token=Uuid::new_v4();let size=stamp.size;
        let Ok(mut tickets)=core.document_tickets.0.lock() else{return denied("unavailable")};
        let now=Instant::now();tickets.retain(|_,t| t.expires>now);
        if tickets.len()>=16{return denied("too_many_pending")}
        tickets.insert(token,Ticket{path:p,stamp,expires:now+Duration::from_secs(90)});
        json!({"ok":true,"status":"confirmation_required","token":token,"name":name,"size_bytes":size,"expires_in_seconds":90})
    }).await.unwrap_or_else(|_|denied("unavailable"))
}
pub(crate) async fn inspect(core: Arc<IntentOsCore>, q: Inspect) -> Value {
    let ticket = Uuid::parse_str(&q.token)
        .ok()
        .and_then(|t| core.document_tickets.0.lock().ok()?.remove(&t));
    let Some(t) = ticket else {
        return denied("expired_or_used");
    };
    if !q.confirmed {
        return denied("cancelled");
    }
    if t.expires <= Instant::now() {
        return denied("expired_or_used");
    }
    if q.section.as_ref().is_some_and(|s| s.chars().count() > 160) {
        return denied("invalid_section");
    }
    let Some(_slot) = slot() else {
        return denied("busy");
    };
    let c = core.clone();
    let result = tokio::task::spawn_blocking(move || {
        if metadata(&c, &t.path).as_ref() != Some(&t.stamp) {
            return None;
        }
        let data = MountGuard::current().read_regular_bytes_verified(&t.path, FILE_LIMIT, |m| {
            Stamp::get(m).as_ref() == Some(&t.stamp)
        })?;
        Some((t, data))
    })
    .await
    .ok()
    .flatten();
    let Some((t, mut bytes)) = result else {
        return denied("file_changed_or_access_revoked");
    };
    let kind = ext(&t.path);
    if kind == "docx" {
        let Some(xml) = docx_part(bytes).await else {
            return denied("unsupported_or_oversized_document");
        };
        bytes = xml;
    }
    tokio::task::spawn_blocking(move || {
        let result = render(&kind, &bytes, q.section.as_deref());
        if metadata(&core, &t.path).as_ref() != Some(&t.stamp) {
            return denied("file_changed_or_access_revoked");
        }
        result
    })
    .await
    .unwrap_or_else(|_| denied("unavailable"))
}
// Use Python's audited standard-library ZIP decoder; open exactly one named
// member from RAM, never extract paths, follow relationships, run macros or read
// from the user's Python environment. Bound archive/entry count, XML expansion,
// child CPU/address space and wall time. No new resident service or dependency.
const ZIP_PART: &str = r#"
import resource,sys,io,zipfile
resource.setrlimit(resource.RLIMIT_CPU,(2,2))
resource.setrlimit(resource.RLIMIT_AS,(128<<20,128<<20))
b=sys.stdin.buffer.read((4<<20)+1)
if len(b)>4<<20:sys.exit(2)
with zipfile.ZipFile(io.BytesIO(b)) as z:
    ents=z.infolist()
    if len(ents)>4096:sys.exit(2)
    w=[i for i in ents if i.filename=='word/document.xml']
    if len(w)!=1:sys.exit(2)
    e=w[0]
    if e.flag_bits&1 or e.file_size>1<<20 or e.compress_type not in (0,8):sys.exit(2)
    with z.open(e) as f:x=f.read((1<<20)+1)
    if len(x)!=e.file_size or len(x)>1<<20:sys.exit(2)
    sys.stdout.buffer.write(x)
"#;
async fn docx_part(data: Vec<u8>) -> Option<Vec<u8>> {
    use std::process::Stdio;
    let mut child = tokio::process::Command::new("/usr/bin/python3")
        .args(["-I", "-S", "-B", "-c", ZIP_PART])
        .env_clear()
        .current_dir("/")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .kill_on_drop(true)
        .spawn()
        .ok()?;
    let mut input = child.stdin.take()?;
    let r = tokio::time::timeout(Duration::from_secs(4), async move {
        input.write_all(&data).await.ok()?;
        drop(input);
        child.wait_with_output().await.ok()
    })
    .await
    .ok()??;
    (r.status.success() && r.stdout.len() <= XML_LIMIT).then_some(r.stdout)
}
fn clean(s: &str) -> String {
    s.chars()
        .filter(|&c| {
            c == '\t'
                || (!c.is_control() && !matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}'))
        })
        .collect()
}
fn render(kind: &str, data: &[u8], section: Option<&str>) -> Value {
    let Ok(raw) = std::str::from_utf8(data) else {
        return denied("unsupported_text_encoding");
    };
    if raw
        .chars()
        .any(|c| c.is_control() && !matches!(c, '\r' | '\n' | '\t' | '\u{c}'))
    {
        return denied("unsupported_text_encoding");
    }
    let section = section.map(str::trim).filter(|s| !s.is_empty());
    let mut headings = Vec::<String>::new();
    let mut out = String::new();
    let mut left = PREVIEW;
    let mut show = section.is_none();
    let mut found = show;
    let mut truncated = false;
    let mut line = |s: &str, heading: bool| {
        if heading {
            let h: String = clean(s.trim()).chars().take(160).collect();
            if !h.is_empty() {
                if headings.len() < MAX_HEADINGS {
                    headings.push(h.clone())
                } else {
                    truncated = true
                }
                if let Some(sec) = section {
                    show = !found && h == sec;
                    if show {
                        found = true
                    }
                }
            }
        }
        if show {
            for c in s
                .chars()
                .filter(|&c| {
                    c == '\t'
                        || (!c.is_control()
                            && !matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}'))
                })
                .chain(std::iter::once('\n'))
            {
                if left == 0 {
                    truncated = true;
                    break;
                }
                out.push(c);
                left -= 1;
            }
        }
    };
    if kind == "docx" {
        let Ok(d) = roxmltree::Document::parse_with_options(
            raw,
            roxmltree::ParsingOptions {
                allow_dtd: false,
                nodes_limit: 50_000,
                ..Default::default()
            },
        ) else {
            return denied("invalid_document");
        };
        let root = d.root_element();
        let Some(ns) = root.tag_name().namespace() else {
            return denied("invalid_document");
        };
        if !matches!(
            ns,
            "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
                | "http://purl.oclc.org/ooxml/wordprocessingml/main"
        ) || root.tag_name().name() != "document"
        {
            return denied("invalid_document");
        }
        let Some(body) = root.children().find(|n| n.has_tag_name((ns, "body"))) else {
            return denied("invalid_document");
        };
        let mut budget = 180_000usize;
        for p in body.descendants().filter(|n| n.has_tag_name((ns, "p"))) {
            // Direct paragraph properties; no expansion of external styles or links.
            let heading = p
                .children()
                .find(|n| n.has_tag_name((ns, "pPr")))
                .is_some_and(|pr| {
                    pr.children().any(|n| {
                        let val = n.attribute((ns, "val")).unwrap_or("");
                        (n.has_tag_name((ns, "outlineLvl"))
                            && val.parse::<u8>().is_ok_and(|n| n < 9))
                            || (n.has_tag_name((ns, "pStyle"))
                                && (val.to_ascii_lowercase().starts_with("heading")
                                    || val.starts_with("标题")))
                    })
                });
            let mut s = String::new();
            for n in p.descendants() {
                let Some(left) = budget.checked_sub(1) else {
                    return denied("unsupported_or_oversized_document");
                };
                budget = left;
                if n.has_tag_name((ns, "t")) {
                    s.push_str(n.text().unwrap_or(""))
                }
            }
            line(&s, heading);
        }
    } else {
        for s in raw.trim_start_matches('\u{feff}').lines() {
            let h = if kind == "md" {
                s.trim_start()
                    .split_once(' ')
                    .filter(|(pre, _)| {
                        pre.len() <= 6 && !pre.is_empty() && pre.bytes().all(|c| c == b'#')
                    })
                    .map(|(_, v)| v)
            } else {
                None
            };
            line(h.unwrap_or(s), h.is_some());
        }
    }
    if !found {
        return denied("section_not_found");
    }
    json!({"ok":true,"status":"preview","sections":headings,"preview":out.trim_end(),"truncated":truncated})
}
