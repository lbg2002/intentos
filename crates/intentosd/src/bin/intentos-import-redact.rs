#![forbid(unsafe_code)]
//! Pipe-only, bounded local helper. Reuses the same redaction policy as normal history.
use anyhow::{Result, ensure};
use intentosd::security_guard::SensitiveDataGuard;
use std::io::{Read, Write};

fn main() -> Result<()> {
    let limit = 96 << 20;
    let mut bytes = Vec::new();
    std::io::stdin().take(limit + 1).read_to_end(&mut bytes)?;
    ensure!(bytes.len() as u64 <= limit, "输入超过上限");
    let mut fields: Vec<String> = serde_json::from_slice(&bytes)?;
    for text in &mut fields {
        *text = SensitiveDataGuard::redact_text(text).0;
    }
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    serde_json::to_writer(&mut out, &fields)?;
    out.flush()?;
    Ok(())
}
