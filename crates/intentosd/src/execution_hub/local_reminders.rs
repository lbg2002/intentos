#![forbid(unsafe_code)]

//! User-confirmed, notification-only reminders in the existing state database.
//! No agent plan, workflow, file watch, model, or privileged action runs at expiry.
use crate::core::IntentOsCore;
use crate::security_guard::{PrivacySessionPolicy, SensitiveDataGuard};
use anyhow::{Result, anyhow, bail, ensure};
use chrono::{DateTime, Utc};
use rusqlite::{Connection, OpenFlags, OptionalExtension, params};
use rustix::time::{
    Itimerspec, TimerfdClockId, TimerfdFlags, TimerfdTimerFlags, timerfd_create, timerfd_settime,
};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::{Arc, Mutex, OnceLock, Weak};
use std::time::Duration;
use tokio::io::unix::AsyncFd;
use tokio::sync::Notify;

const SCHEMA: &str = "CREATE TABLE IF NOT EXISTS local_reminders_v1 (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, due INTEGER NOT NULL,
 repeat_min INTEGER, channel TEXT NOT NULL CHECK(channel IN ('desktop','island')),
 status TEXT NOT NULL CHECK(status IN ('pending','paused','delivering','completed','cancelled')),
 last_result TEXT NOT NULL DEFAULT 'not_due', unread INTEGER NOT NULL DEFAULT 0,
 occurrence INTEGER, created INTEGER NOT NULL
); CREATE INDEX IF NOT EXISTS local_reminders_due ON local_reminders_v1(status,due);";
type WakeMap = Mutex<HashMap<PathBuf, Weak<Notify>>>;
static WAKES: OnceLock<WakeMap> = OnceLock::new();
fn wakes() -> &'static WakeMap {
    WAKES.get_or_init(Default::default)
}

fn wake(path: &Path) -> Option<Arc<Notify>> {
    wakes().lock().ok()?.get(path)?.upgrade()
}
fn connection(path: &Path) -> Result<Connection> {
    let c = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_WRITE)?;
    c.busy_timeout(Duration::from_millis(600))?;
    Ok(c)
}
fn exists(c: &Connection) -> Result<bool> {
    Ok(c.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_reminders_v1')",[],|r|r.get::<_,bool>(0))?)
}
fn clock() -> i64 {
    Utc::now().timestamp()
}
fn iso(epoch: i64) -> String {
    DateTime::from_timestamp(epoch, 0)
        .map(|d| d.to_rfc3339())
        .unwrap_or_default()
}

#[derive(Debug)]
struct Occurrence {
    id: String,
    due: i64,
    repeat: Option<i64>,
    channel: String,
}
fn next_after(due: i64, repeat: i64, now: i64) -> i64 {
    let seconds = repeat * 60;
    due + ((now.saturating_sub(due).max(0)) / seconds + 1) * seconds
}
fn row(c: &Connection, id: &str) -> Result<Value> {
    Ok(c.query_row(
        "SELECT id,title,due,repeat_min,channel,status,last_result,unread,occurrence,created
                    FROM local_reminders_v1 WHERE id=?1",
        [id],
        row_json,
    )
    .optional()?
    .ok_or_else(|| anyhow!("提醒不存在"))?)
}
fn row_json(r: &rusqlite::Row<'_>) -> rusqlite::Result<Value> {
    Ok(
        json!({"id":r.get::<_,String>(0)?,"title":r.get::<_,String>(1)?,
    "due_at":iso(r.get(2)?),"repeat_minutes":r.get::<_,Option<i64>>(3)?,"channel":r.get::<_,String>(4)?,
    "status":r.get::<_,String>(5)?,"last_result":r.get::<_,String>(6)?,"unread":r.get::<_,i64>(7)?!=0,
    "last_occurrence":r.get::<_,Option<i64>>(8)?.map(iso),"created_at":iso(r.get(9)?)}),
    )
}

fn permits(payload: &Value) -> bool {
    let explicit = match payload.get("privacy_policy") {
        None | Some(Value::Null) => None,
        Some(Value::String(value)) => match PrivacySessionPolicy::parse_policy_str(value) {
            Some(p) => Some(p),
            None => return false,
        },
        _ => return false,
    };
    let incognito = match payload.get("incognito") {
        None => false,
        Some(Value::Bool(v)) => *v,
        _ => return false,
    };
    let session = match payload.get("session_id") {
        None | Some(Value::Null) => None,
        Some(Value::String(id)) => Some(id.as_str()),
        _ => return false,
    };
    PrivacySessionPolicy::resolve(explicit, incognito, session).allows_memory_write()
}
pub fn handle(core: &IntentOsCore, action: &str, payload: &Value) -> Result<Value> {
    ensure!(
        permits(payload),
        "无痕或临时只读会话不读取、创建或改动持久提醒"
    );
    let obj = payload
        .as_object()
        .ok_or_else(|| anyhow!("提醒参数必须为对象"))?;
    let keys: &[&str] = match action {
        "reminder_list" => &["offset", "limit"],
        "reminder_create" => &[
            "id",
            "title",
            "due_at",
            "repeat_minutes",
            "channel",
            "confirmed",
        ],
        _ => &["id", "confirmed"],
    };
    ensure!(
        obj.keys().all(|key| keys.contains(&key.as_str())
            || matches!(key.as_str(), "privacy_policy" | "incognito" | "session_id")),
        "提醒只支持明确的通知规则，不接受其他动作或参数"
    );
    let path = core.paths.state_db_path();
    let mut db = connection(&path)?;
    if action == "reminder_list" {
        // Legacy clients retain their full, bounded result. Native settings explicitly
        // negotiates a small page: counting and fetching share one SQLite snapshot.
        let page = obj.contains_key("offset") || obj.contains_key("limit");
        let size = if page {
            match obj.get("limit") {
                None => 20,
                Some(v) => v
                    .as_u64()
                    .filter(|n| (1..=100).contains(n))
                    .ok_or_else(|| anyhow!("提醒页大小须为1–100"))?,
            }
        } else {
            1000
        };
        let requested = match obj.get("offset") {
            None => 0,
            Some(v) => v
                .as_u64()
                .filter(|n| *n <= 1000)
                .ok_or_else(|| anyhow!("提醒页偏移须为0–1000"))?,
        };
        let tx = db.transaction()?;
        let (rows, total, start) = if exists(&tx)? {
            let total: u64 =
                tx.query_row("SELECT COUNT(*) FROM local_reminders_v1", [], |r| r.get(0))?;
            let start = (requested / size).min(total.saturating_sub(1) / size) * size;
            let mut st = tx.prepare("SELECT id,title,due,repeat_min,channel,status,last_result,unread,occurrence,created
                FROM local_reminders_v1 ORDER BY unread DESC,CASE status WHEN 'pending' THEN 0 WHEN 'paused' THEN 1 ELSE 2 END,due ASC,id LIMIT ?1 OFFSET ?2")?;
            let rows = st
                .query_map(params![size, start], row_json)?
                .collect::<rusqlite::Result<Vec<_>>>()?;
            (rows, total, start)
        } else {
            (Vec::new(), 0, 0)
        };
        tx.commit()?;
        let mut out = json!({"reminders":rows,"scheduler_active":wake(&path).is_some()});
        if page {
            out["total"] = json!(total);
            out["offset"] = json!(start);
        }
        return Ok(out);
    }
    // A local CLI must reach the existing daemon, not silently embed a dormant scheduler.
    let notifier =
        wake(&path).ok_or_else(|| anyhow!("提醒调度器未运行；请先启动 IntentOS 服务"))?;
    ensure!(
        payload.get("confirmed").and_then(Value::as_bool) == Some(true),
        "请明确确认本次本地提醒操作"
    );
    let id = payload
        .get("id")
        .and_then(Value::as_str)
        .ok_or_else(|| anyhow!("缺少提醒 ID"))?;
    ensure!(
        uuid::Uuid::parse_str(id).is_ok_and(|v| v.to_string() == id),
        "无效的提醒 ID"
    );
    let tx = db.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    if action == "reminder_create" {
        tx.execute_batch(SCHEMA)?;
        let title = payload
            .get("title")
            .and_then(Value::as_str)
            .ok_or_else(|| anyhow!("请填写提醒名称"))?
            .trim();
        ensure!(
            !title.is_empty()
                && title.chars().count() <= 160
                && !title.chars().any(char::is_control),
            "提醒名称长度 1–160 字且不含控制字符"
        );
        let (title, changed) = SensitiveDataGuard::redact_text(title);
        ensure!(!changed, "提醒名称可能含凭据，请改用不含敏感信息的名称");
        let due = DateTime::parse_from_rfc3339(
            payload
                .get("due_at")
                .and_then(Value::as_str)
                .ok_or_else(|| anyhow!("请指定带时区的 ISO 日期"))?,
        )?
        .timestamp();
        let repeat = match payload.get("repeat_minutes") {
            None | Some(Value::Null) => None,
            Some(v) => Some(
                v.as_i64()
                    .filter(|x| (1..=44640).contains(x))
                    .ok_or_else(|| anyhow!("重复间隔须为 1–44640 分钟"))?,
            ),
        };
        let channel = match payload.get("channel") {
            None => "desktop",
            Some(Value::String(v)) => v.as_str(),
            _ => bail!("无效通知途径"),
        };
        ensure!(matches!(channel, "desktop" | "island"), "不支持通知途径");
        let old = tx
            .query_row(
                "SELECT title,due,repeat_min,channel FROM local_reminders_v1 WHERE id=?1",
                [id],
                |r| {
                    Ok((
                        r.get::<_, String>(0)?,
                        r.get::<_, i64>(1)?,
                        r.get::<_, Option<i64>>(2)?,
                        r.get::<_, String>(3)?,
                    ))
                },
            )
            .optional()?;
        if let Some(old) = old {
            ensure!(
                old == (title.clone(), due, repeat, channel.to_string()),
                "提醒标识冲突，不覆盖此前规则"
            );
        } else {
            let now = clock();
            ensure!(
                due > now && due <= now + 730 * 86400,
                "请指定未来两年内的提醒时间"
            );
            let total: i64 =
                tx.query_row("SELECT count(*) FROM local_reminders_v1", [], |r| r.get(0))?;
            let live:i64=tx.query_row("SELECT count(*) FROM local_reminders_v1 WHERE status IN ('pending','paused','delivering')",[],|r|r.get(0))?;
            ensure!(
                total < 1000 && live < 128,
                "提醒数量已达上限，请取消或删除旧提醒"
            );
            tx.execute("INSERT INTO local_reminders_v1(id,title,due,repeat_min,channel,status,created) VALUES(?1,?2,?3,?4,?5,'pending',?6)",params![id,title,due,repeat,channel,now])?;
        }
    } else {
        ensure!(exists(&tx)?, "提醒不存在");
        let n=match action {
            "reminder_pause"=>tx.execute("UPDATE local_reminders_v1 SET status='paused' WHERE id=?1 AND status='pending'",[id])?,
            "reminder_resume"=>tx.execute("UPDATE local_reminders_v1 SET status='pending' WHERE id=?1 AND status='paused'",[id])?,
            // Sending in progress cannot be undone. Persist the ambiguity and no replay.
            "reminder_cancel"=>tx.execute("UPDATE local_reminders_v1 SET last_result=CASE WHEN status='delivering' THEN 'unknown' ELSE last_result END,status='cancelled' WHERE id=?1 AND status IN ('pending','paused','delivering')",[id])?,
            "reminder_ack"=>tx.execute("UPDATE local_reminders_v1 SET unread=0 WHERE id=?1",[id])?,
            "reminder_delete"=>tx.execute("DELETE FROM local_reminders_v1 WHERE id=?1 AND status IN ('completed','cancelled')",[id])?,
            _=>bail!("未知本地提醒操作"),
        };
        ensure!(n == 1, "提醒状态不允许此操作；请刷新后再试");
    }
    let result = if action == "reminder_delete" {
        json!({"deleted":true})
    } else {
        json!({"reminder":row(&tx,id)?})
    };
    tx.commit()?;
    // The time/label stays in the local reminder table, not the general audit preview.
    let _ = core.state_db.record_audit(
        None,
        action,
        "user_explicit",
        "setting",
        "allow",
        "saved",
        &json!({"reminder_id":id}),
        None,
    );

    notifier.notify_one();
    Ok(result)
}

fn next_due(path: &Path) -> Result<Option<i64>> {
    let c = connection(path)?;
    if !exists(&c)? {
        return Ok(None);
    }
    Ok(c.query_row(
        "SELECT MIN(due) FROM local_reminders_v1 WHERE status='pending'",
        [],
        |r| r.get(0),
    )?)
}
fn claim(path: &Path, now: i64) -> Result<Option<Occurrence>> {
    let mut c = connection(path)?;
    if !exists(&c)? {
        return Ok(None);
    }
    let tx = c.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let item=tx.query_row("SELECT id,due,repeat_min,channel FROM local_reminders_v1 WHERE status='pending' AND due<=?1 ORDER BY due,id LIMIT 1",[now],|r|Ok(Occurrence{id:r.get(0)?,due:r.get(1)?,repeat:r.get(2)?,channel:r.get(3)?})).optional()?;
    if let Some(o) = &item {
        ensure!(tx.execute("UPDATE local_reminders_v1 SET status='delivering',occurrence=due,last_result='attempting',unread=1 WHERE id=?1 AND status='pending' AND due=?2",params![o.id,o.due])?==1,"提醒已变化");
    }
    tx.commit()?;
    Ok(item)
}
fn finish(path: &Path, item: &Occurrence, result: &str, now: i64) -> Result<()> {
    let c = connection(path)?;
    let next = item.repeat.map(|m| next_after(item.due, m, now));
    c.execute(
        "UPDATE local_reminders_v1 SET status=?1,due=COALESCE(?2,due),last_result=?3,unread=1
              WHERE id=?4 AND status='delivering' AND occurrence=?5",
        params![
            if next.is_some() {
                "pending"
            } else {
                "completed"
            },
            next,
            result,
            item.id,
            item.due
        ],
    )?;
    Ok(())
}
fn reconcile(path: &Path) -> Result<()> {
    let c = connection(path)?;
    if !exists(&c)? {
        return Ok(());
    }
    // A crash between claiming and delivery acknowledgement is ambiguous. Never
    // replay that occurrence. Repeat reminders resume at their next future slot.
    let mut stmt = c.prepare(
        "SELECT id,due,repeat_min,channel FROM local_reminders_v1 WHERE status='delivering'",
    )?;
    let rows = stmt
        .query_map([], |r| {
            Ok(Occurrence {
                id: r.get(0)?,
                due: r.get(1)?,
                repeat: r.get(2)?,
                channel: r.get(3)?,
            })
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    drop(stmt);
    drop(c);
    for o in rows {
        finish(path, &o, "unknown", clock())?;
    }
    Ok(())
}

async fn wait_at(epoch: i64) -> Result<()> {
    // The current Tokio version deprecates the old safe constructor for
    // arbitrary AsRawFd implementations. Here rustix returns a genuine OwnedFd,
    // which remains valid throughout AsyncFd's lifetime; keep unsafe forbidden.
    #[allow(deprecated)]
    let fd = AsyncFd::new(timerfd_create(
        TimerfdClockId::Realtime,
        TimerfdFlags::CLOEXEC | TimerfdFlags::NONBLOCK,
    )?)?;
    timerfd_settime(
        fd.get_ref(),
        TimerfdTimerFlags::ABSTIME | TimerfdTimerFlags::CANCEL_ON_SET,
        &Itimerspec {
            it_interval: rustix::time::Timespec {
                tv_sec: 0,
                tv_nsec: 0,
            },
            it_value: rustix::time::Timespec {
                tv_sec: epoch,
                tv_nsec: 0,
            },
        },
    )?;
    loop {
        let mut ready = fd.readable().await?;
        match ready.try_io(|outer| {
            let mut bytes = [0u8; 8];
            match rustix::io::read(outer.get_ref(), &mut bytes[..]) {
                Ok(_) => Ok(()),
                Err(e) if e == rustix::io::Errno::CANCELED => Ok(()),
                Err(e) => Err(std::io::Error::from_raw_os_error(e.raw_os_error())),
            }
        }) {
            Ok(result) => return Ok(result?),
            Err(_) => continue,
        }
    }
}

// Only known DBus methods with a fixed generic string. Never send title,
// confirmation data, commands, file names or user content. Query the existing
// unique owner first, so no optional notification service is auto-started.
async fn gdbus(args: &[&str]) -> Option<String> {
    let exe = intentos_capability_sdk::resolve_trusted_executable("gdbus")?;
    if std::env::var_os("DBUS_SESSION_BUS_ADDRESS").is_none() {
        return None;
    }
    let output = tokio::time::timeout(
        Duration::from_secs(3),
        tokio::process::Command::new(exe)
            .args(args)
            .stdin(Stdio::null())
            .stderr(Stdio::null())
            .kill_on_drop(true)
            .output(),
    )
    .await
    .ok()?
    .ok()?;
    if !output.status.success() || output.stdout.len() > 16384 {
        return None;
    }
    String::from_utf8(output.stdout).ok()
}
async fn owner(name: &str) -> Option<String> {
    let raw = gdbus(&[
        "call",
        "--session",
        "--timeout",
        "1",
        "--dest",
        "org.freedesktop.DBus",
        "--object-path",
        "/org/freedesktop/DBus",
        "--method",
        "org.freedesktop.DBus.GetNameOwner",
        name,
    ])
    .await?;
    let id = raw.trim().strip_prefix("('")?.strip_suffix("',)")?;
    if !id.starts_with(':')
        || id.len() > 64
        || !id[1..].bytes().all(|b| b.is_ascii_digit() || b == b'.')
    {
        return None;
    }
    Some(id.to_string())
}
async fn send(channel: &str) -> &'static str {
    let service = if channel == "island" {
        "io.github.lbg2002.LiquidShell"
    } else {
        "org.freedesktop.Notifications"
    };
    let Some(dest) = owner(service).await else {
        return "unavailable";
    };
    if channel == "island" {
        let id = format!("intentos-reminder:{}", uuid::Uuid::new_v4().simple());
        let token = format!(
            "{}{}",
            uuid::Uuid::new_v4().simple(),
            uuid::Uuid::new_v4().simple()
        );
        // This is the documented Liquid Shell AgentActivity protocol used by
        // liquid-ctl notify, not a second bridge. Do not grant access or retry.
        let payload=json!({"op":"create","id":id,"token":token,"payload":{"title":"IntentOS 有一项到期提醒","sourceLabel":"IntentOS","ttlMs":12000,"kind":"alert"}}).to_string();
        let Some(raw) = gdbus(&[
            "call",
            "--session",
            "--timeout",
            "2",
            "--dest",
            &dest,
            "--object-path",
            "/io/github/lbg2002/LiquidShell/Island",
            "--method",
            "io.github.lbg2002.LiquidShell.Island.AgentActivity",
            &payload,
        ])
        .await
        else {
            return "unknown";
        };
        let accepted = raw
            .trim()
            .strip_prefix("('")
            .and_then(|v| v.strip_suffix("',)"))
            .and_then(|v| serde_json::from_str::<Value>(v).ok())
            .and_then(|v| v.get("ok").and_then(Value::as_bool));
        match accepted {
            Some(true) => "accepted",
            Some(false) => "unavailable",
            None => "unknown",
        }
    } else {
        let Some(raw) = gdbus(&[
            "call",
            "--session",
            "--timeout",
            "2",
            "--dest",
            &dest,
            "--object-path",
            "/org/freedesktop/Notifications",
            "--method",
            "org.freedesktop.Notifications.Notify",
            "IntentOS",
            "0",
            "",
            "IntentOS 有一项到期提醒",
            "",
            "[]",
            "{}",
            "5000",
        ])
        .await
        else {
            return "unknown";
        };
        if raw
            .trim()
            .strip_prefix("(uint32 ")
            .and_then(|s| s.strip_suffix(",)"))
            .and_then(|v| v.parse::<u32>().ok())
            .is_some_and(|n| n > 0)
        {
            "accepted"
        } else {
            "unknown"
        }
    }
}

// Retry only resource contention and other recognized transient failures.
// Invalid state, permissions and unsupported clocks must not cause idle polling.
fn transient_error(error: &anyhow::Error) -> bool {
    if let Some(rusqlite::Error::SqliteFailure(e, _)) = error.downcast_ref::<rusqlite::Error>() {
        use rusqlite::ErrorCode::*;
        return matches!(
            e.code,
            DatabaseBusy | DatabaseLocked | OperationInterrupted | OutOfMemory | SchemaChanged
        );
    }
    let errno = error
        .downcast_ref::<std::io::Error>()
        .and_then(|e| e.raw_os_error())
        .or_else(|| {
            error
                .downcast_ref::<rustix::io::Errno>()
                .map(|e| e.raw_os_error())
        });
    matches!(
        errno,
        Some(libc::EAGAIN | libc::EINTR | libc::EBUSY | libc::ENOMEM | libc::EMFILE | libc::ENFILE)
    )
}

async fn scheduler_step(
    path: &Path,
    notify: &Notify,
    reconcile_needed: &mut bool,
    pending_ack: &mut Option<(Occurrence, &'static str)>,
) -> Result<()> {
    if *reconcile_needed {
        reconcile(path)?;
        *reconcile_needed = false;
    }
    // A send may already have reached its recipient. Keep its result and
    // retry the conditional local acknowledgement only, never the send.
    if let Some((o, result)) = pending_ack {
        finish(path, o, result, clock())?;
        *pending_ack = None;
    }
    match next_due(path)? {
        Some(when) if when <= clock() => {
            if let Some(o) = claim(path, clock())? {
                let result = send(&o.channel).await;
                *pending_ack = Some((o, result));
            }
        }
        Some(when) => tokio::select! {
            result=wait_at(when)=>result?,
            _=notify.notified()=>{},
        },
        None => notify.notified().await, // healthy idle: no timer
    }
    Ok(())
}

pub fn spawn(path: PathBuf) -> Result<()> {
    // A second daemon must not treat the first daemon's inflight delivery as
    // a crash. Hold a process-scoped lock solely for the scheduler lifetime.
    use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
    let lock_path = path.with_file_name("local-reminders.lock");
    let lock = std::fs::OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(lock_path)?;
    let meta = lock.metadata()?;
    ensure!(
        meta.is_file()
            && meta.nlink() == 1
            && meta.uid() == std::fs::metadata("/proc/self")?.uid()
            && meta.mode() & 0o077 == 0,
        "提醒进程锁不安全"
    );
    rustix::fs::flock(&lock, rustix::fs::FlockOperation::NonBlockingLockExclusive)?;
    let mut reconcile_needed = match reconcile(&path) {
        Ok(()) => false,
        Err(e) if transient_error(&e) => true,
        Err(e) => return Err(e),
    };
    let notify = Arc::new(Notify::new());
    {
        let mut map = wakes().lock().map_err(|_| anyhow!("提醒调度器不可用"))?;
        ensure!(
            map.get(&path).and_then(Weak::upgrade).is_none(),
            "提醒调度器已运行"
        );
        map.retain(|_, v| v.strong_count() > 0);
        map.insert(path.clone(), Arc::downgrade(&notify));
    }
    tokio::spawn(async move {
        let _lock = lock;
        let initial = Duration::from_millis(250);
        let mut delay = initial;
        let mut pending_ack = None;
        loop {
            match scheduler_step(&path, &notify, &mut reconcile_needed, &mut pending_ack).await {
                Ok(()) => delay = initial,
                Err(e) if transient_error(&e) => {
                    tracing::warn!(
                        "reminder scheduler temporarily busy; retrying in up to {:?}",
                        delay
                    );
                    tokio::select! {
                        _=tokio::time::sleep(delay)=>{},
                        _=notify.notified()=>{},
                    }
                    delay = delay.saturating_mul(2).min(Duration::from_secs(30));
                }
                Err(_) => {
                    tracing::warn!("reminder scheduler unavailable; waiting for a state change");
                    notify.notified().await;
                    delay = initial;
                }
            }
        }
    });
    Ok(())
}
