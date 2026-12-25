use intentos_protocol::PrivacySessionPolicy;
use intentosd::core::IntentOsCore;
use intentosd::world_state::{ResourceResolution, resolve_resource_for_core};
use std::path::PathBuf;

#[test]
fn local_metadata_does_not_follow_or_expand_scope() {
    let fixture = tempfile::Builder::new()
        .prefix("intentos-world-fixture-")
        .tempdir()
        .unwrap();
    let base = fixture.path().join("base");
    let docs = base.join("Documents");
    std::fs::create_dir_all(&docs).unwrap();
    let allowed = docs.join("allowed.md");
    let outside = fixture.path().join("outside.md");
    let linked = docs.join("linked.md");
    std::fs::write(&allowed, "# synthetic").unwrap();
    std::fs::write(&outside, "# synthetic outside").unwrap();
    std::os::unix::fs::symlink(&outside, &linked).unwrap();
    let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    let core = IntentOsCore::initialize(Some(&base), repo).unwrap();
    let resolve = |p: &std::path::Path| {
        resolve_resource_for_core(
            &core,
            &p.to_string_lossy(),
            None,
            None,
            PrivacySessionPolicy::Standard,
        )
    };
    assert!(matches!(resolve(&allowed), ResourceResolution::Single(_)));
    for path in [outside, linked, docs.join("unknown-mount/never-read.md")] {
        assert!(matches!(
            resolve(&path),
            ResourceResolution::Unavailable { .. }
        ));
    }
}
