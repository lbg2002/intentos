//! Provider continuation is not synonymous with the user's local chat archive.
//! Keep a bounded, process-local chain, bound to the exact model route. Only the
//! provider's own ordinary text-only replies are eligible. Never reconstruct it
//! from UI/session/import/database rows lacking origin and disclosure provenance.
use crate::memory_hub::{
    CompressedSessionHistory, ContextDecayConfig, HydratedQaTurn, compress_qa_turns_detailed,
};
use chrono::Utc;
use std::collections::{HashMap, VecDeque};
use std::sync::Mutex;
use std::time::{Duration, Instant};

#[derive(Default)]
pub(crate) struct OutboundHistory(Mutex<HashMap<String, Chain>>);
struct Chain {
    target: String,
    pairs: VecDeque<(String, String)>,
    touched: Instant,
}

impl OutboundHistory {
    pub fn get(&self, sid: &str, target: &str) -> CompressedSessionHistory {
        let Ok(mut map) = self.0.lock() else {
            return Default::default();
        };
        map.retain(|_, c| c.touched.elapsed() < Duration::from_secs(15 * 60));
        if map.get(sid).is_some_and(|c| c.target != target) {
            map.remove(sid);
        }
        let Some(chain) = map.get_mut(sid) else {
            return Default::default();
        };
        chain.touched = Instant::now();
        let h = chain
            .pairs
            .iter()
            .map(|(q, a)| HydratedQaTurn {
                user_question: q.clone(),
                clean_assistant_answer: a.clone(),
                raw_assistant_chars: a.chars().count(),
                dropped_tool_records: 0,
                dropped_overhead_tokens: 0,
                created_epoch: None,
                mentioned_entities: vec![],
            })
            .collect::<Vec<_>>();
        drop(map);
        let (turns, ancient_summary_anchor, stats, tiers) =
            compress_qa_turns_detailed(&h, &ContextDecayConfig::default(), Utc::now().timestamp());
        CompressedSessionHistory {
            turns,
            ancient_summary_anchor,
            stats,
            tiers,
        }
    }
    pub fn record(&self, sid: &str, target: &str, q: &str, a: &str) {
        if q.len().saturating_add(a.len()) > 24 * 1024 || q.is_empty() || a.is_empty() {
            self.clear(sid);
            return;
        }
        if let Ok(mut map) = self.0.lock() {
            if map.len() >= 32
                && !map.contains_key(sid)
                && let Some(old) = map
                    .iter()
                    .min_by_key(|(_, c)| c.touched)
                    .map(|(s, _)| s.clone())
            {
                map.remove(&old);
            }
            let c = map.entry(sid.to_owned()).or_insert_with(|| Chain {
                target: target.to_string(),
                pairs: VecDeque::new(),
                touched: Instant::now(),
            });
            if c.target != target {
                c.pairs.clear();
                c.target = target.to_string();
            }
            if c.pairs.len() >= 8 {
                c.pairs.pop_front();
            }
            c.pairs.push_back((q.to_string(), a.to_string()));
            c.touched = Instant::now();
        }
    }
    pub fn clear(&self, sid: &str) {
        if let Ok(mut m) = self.0.lock() {
            m.remove(sid);
        }
    }
}
