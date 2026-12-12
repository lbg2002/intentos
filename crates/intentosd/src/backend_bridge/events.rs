//! Ordered and bounded event replay shared by socket polling and SSE.
use super::providers_cli::scrub_text_secrets;
use crate::security_guard::SensitiveDataGuard;
use chrono::Utc;
use intentos_protocol::{AgentEvent, AgentEventKind};
use serde::{Deserialize, Serialize};
use std::{collections::VecDeque, sync::Mutex};
use tokio::sync::broadcast;

/// Maximum buffered `AgentEvent` items per turn before oldest events roll off (`H10`).
pub const MAX_TURN_EVENT_RING: usize = 256;
fn scrub_event_str(raw: &str) -> String {
    let scrubbed = scrub_text_secrets(raw);
    SensitiveDataGuard::redact_text(&scrubbed).0
}

/// Scrub every string field inside an `AgentEventKind` via `SensitiveDataGuard` + `scrub_text_secrets`
/// BEFORE sequence assignment, ring-buffer insertion, or broadcast (`H10`).
pub fn scrub_agent_event_kind(kind: AgentEventKind) -> AgentEventKind {
    match kind {
        AgentEventKind::Started => AgentEventKind::Started,
        AgentEventKind::GoalResolved => AgentEventKind::GoalResolved,
        AgentEventKind::MessageDelta { delta } => AgentEventKind::MessageDelta {
            delta: scrub_event_str(&delta),
        },
        AgentEventKind::ToolStarted {
            step_id,
            capability_id,
        } => AgentEventKind::ToolStarted {
            step_id: scrub_event_str(&step_id),
            capability_id: scrub_event_str(&capability_id),
        },
        AgentEventKind::ToolCompleted {
            step_id,
            capability_id,
            status,
            duration_ms,
        } => AgentEventKind::ToolCompleted {
            step_id: scrub_event_str(&step_id),
            capability_id: scrub_event_str(&capability_id),
            status: scrub_event_str(&status),
            duration_ms,
        },
        AgentEventKind::AwaitingApproval {
            approval_id,
            capability_id,
        } => AgentEventKind::AwaitingApproval {
            approval_id: scrub_event_str(&approval_id),
            capability_id: scrub_event_str(&capability_id),
        },
        AgentEventKind::Progress { stage, detail } => AgentEventKind::Progress {
            stage: scrub_event_str(&stage),
            detail: scrub_event_str(&detail),
        },
        AgentEventKind::Completed { task_status } => AgentEventKind::Completed {
            task_status: scrub_event_str(&task_status),
        },
        AgentEventKind::Failed { error } => AgentEventKind::Failed {
            error: scrub_event_str(&error),
        },
        AgentEventKind::Cancelled => AgentEventKind::Cancelled,
    }
}

struct TurnEventRingState {
    next_seq: u64,
    dropped_before_seq: u64,
    done: bool,
    task_status: Option<String>,
    ring: VecDeque<AgentEvent>,
}

/// Snapshot returned by `poll_turn_events` (`since_seq` replay + backpressure metadata).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TurnEventPollSnapshot {
    pub turn_id: String,
    pub since_seq: u64,
    pub next_seq: u64,
    pub dropped_before_seq: u64,
    pub done: bool,
    pub task_status: Option<String>,
    pub events: Vec<AgentEvent>,
}

/// Atomic replay + live broadcast subscription for SSE `/api/turn-events`.
pub struct TurnEventSubscription {
    pub snapshot: TurnEventPollSnapshot,
    pub rx: broadcast::Receiver<AgentEvent>,
}

/// Per-turn `AgentEvent` ring buffer (`max 256 events/turn`) + `tokio::sync::broadcast` bus (`H10`).
pub struct AgentTurnEventBus {
    pub turn_id: String,
    state: Mutex<TurnEventRingState>,
    tx: broadcast::Sender<AgentEvent>,
}

impl AgentTurnEventBus {
    pub fn new(turn_id: impl Into<String>) -> Self {
        let (tx, _rx) = broadcast::channel(MAX_TURN_EVENT_RING);
        Self {
            turn_id: turn_id.into(),
            state: Mutex::new(TurnEventRingState {
                next_seq: 0,
                dropped_before_seq: 0,
                done: false,
                task_status: None,
                ring: VecDeque::with_capacity(64),
            }),
            tx,
        }
    }

    /// Scrub, assign strictly monotonic `seq` (`1, 2, ...`), store in bounded ring (`<= 256`),
    /// and broadcast to live subscribers.
    pub fn emit(&self, task_id: Option<String>, kind: AgentEventKind) -> AgentEvent {
        self.publish(task_id, kind, false)
            .expect("unconditional publish")
    }

    fn publish(
        &self,
        task_id: Option<String>,
        kind: AgentEventKind,
        terminal_only: bool,
    ) -> Option<AgentEvent> {
        let scrubbed_kind = scrub_agent_event_kind(kind);
        let scrubbed_task_id = task_id.map(|t| scrub_event_str(&t));
        let timestamp_ms = Utc::now().timestamp_millis();

        let event = {
            let mut guard = self.state.lock().unwrap();
            if guard.done {
                // Keep late progress from replacing a terminal boundary.
                return if terminal_only {
                    None
                } else {
                    guard.ring.back().cloned()
                };
            }
            guard.next_seq += 1;
            let seq = guard.next_seq;
            match &scrubbed_kind {
                AgentEventKind::Completed { task_status } => {
                    guard.done = true;
                    guard.task_status = Some(task_status.clone());
                }
                AgentEventKind::Failed { .. } => {
                    guard.done = true;
                    guard.task_status = Some("failed".to_string());
                }
                AgentEventKind::Cancelled => {
                    guard.done = true;
                    guard.task_status = Some("cancelled".to_string());
                }
                AgentEventKind::AwaitingApproval { .. } => {
                    guard.done = true;
                    guard.task_status = Some("waiting_approval".to_string());
                }
                _ => {}
            }
            let ev = AgentEvent {
                seq,
                turn_id: self.turn_id.clone(),
                task_id: scrubbed_task_id,
                timestamp_ms,
                kind: scrubbed_kind,
            };
            while guard.ring.len() >= MAX_TURN_EVENT_RING {
                if let Some(evicted) = guard.ring.pop_front() {
                    guard.dropped_before_seq = evicted.seq;
                }
            }
            guard.ring.push_back(ev.clone());
            // Publish while holding the sequence lock so two writers cannot invert events.
            let _ = self.tx.send(ev.clone());
            ev
        };
        Some(event)
    }

    /// Emit a terminal event (`Completed`, `Failed`, `Cancelled`, or `AwaitingApproval`) only if
    /// the bus has not already recorded a stream-ending boundary event.
    pub fn emit_terminal_once(
        &self,
        task_id: Option<String>,
        kind: AgentEventKind,
    ) -> Option<AgentEvent> {
        self.publish(task_id, kind, true)
    }

    pub fn poll_since(&self, since_seq: u64) -> TurnEventPollSnapshot {
        let guard = self.state.lock().unwrap();
        let events = guard
            .ring
            .iter()
            .filter(|ev| ev.seq > since_seq)
            .cloned()
            .collect();
        TurnEventPollSnapshot {
            turn_id: self.turn_id.clone(),
            since_seq,
            next_seq: guard.next_seq,
            dropped_before_seq: guard.dropped_before_seq,
            done: guard.done,
            task_status: guard.task_status.clone(),
            events,
        }
    }

    pub fn subscribe_since(&self, since_seq: u64) -> TurnEventSubscription {
        let guard = self.state.lock().unwrap();
        let rx = self.tx.subscribe();
        let events = guard
            .ring
            .iter()
            .filter(|ev| ev.seq > since_seq)
            .cloned()
            .collect();
        let snapshot = TurnEventPollSnapshot {
            turn_id: self.turn_id.clone(),
            since_seq,
            next_seq: guard.next_seq,
            dropped_before_seq: guard.dropped_before_seq,
            done: guard.done,
            task_status: guard.task_status.clone(),
            events,
        };
        TurnEventSubscription { snapshot, rx }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[tokio::test]
    async fn audit_gap_wakeup_and_terminal_order() {
        let bus = AgentTurnEventBus::new("audit");
        for _ in 0..300 {
            bus.emit(None, AgentEventKind::GoalResolved);
        }
        let mut sub = bus.subscribe_since(0);
        assert_eq!(sub.snapshot.dropped_before_seq, 44);
        assert_eq!(sub.snapshot.events[0].seq, 45);
        assert!(bus.poll_since(300).events.is_empty());
        assert!(
            bus.emit_terminal_once(None, AgentEventKind::Cancelled)
                .is_some()
        );
        assert_eq!(sub.rx.recv().await.unwrap().seq, 301);
        assert!(
            bus.emit_terminal_once(None, AgentEventKind::Cancelled)
                .is_none()
        );
        bus.emit(None, AgentEventKind::GoalResolved);
        assert_eq!(bus.poll_since(300).events.len(), 1);
    }
}
