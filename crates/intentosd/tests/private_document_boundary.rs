//! Installed-library negative test. A synthetic base-dir is NOT a content grant.
use intentosd::core::IntentOsCore;
use intentosd::memory_hub::MemoryHubDb;
use intentosd::memory_hub::document_outline::{
    get_document_outline_by_path, index_document_file, index_documents_offloaded,
    list_document_outlines_preview, search_document_outlines, sync_document_outlines,
};
use rusqlite::params;
use std::path::PathBuf;

#[tokio::test]
async fn no_legacy_document_content_without_independent_authorization() {
    let fixture = tempfile::tempdir().unwrap();
    let base = fixture.path().join("synthetic");
    let docs = base.join("Documents");
    std::fs::create_dir_all(&docs).unwrap();
    let inside = docs.join("fixture.md");
    let outside = fixture.path().join("outside.md");
    std::fs::write(&inside, "# Synthetic outline\nFixture inside").unwrap();
    std::fs::write(&outside, "# Synthetic private\nFixture outside").unwrap();
    let linked = docs.join("link.md");
    std::os::unix::fs::symlink(&outside, &linked).unwrap();
    // Never touch a real mount; even an unknown absolute path must be rejected
    // before the legacy parser attempts metadata or path resolution.
    let absent_mount = fixture.path().join("not-mounted/document.md");
    let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    let core = IntentOsCore::initialize(Some(&base), repo).unwrap();
    let db = MemoryHubDb::open_for_core(&core).unwrap();
    let conn = rusqlite::Connection::open(db.db_path()).unwrap();
    conn.execute(
        "INSERT INTO document_outlines(path,mtime_epoch,size_bytes,doc_title,doc_summary,headings_json,sections_json,keywords,indexed_epoch)
         VALUES(?1,1,16,'synthetic private','synthetic cached body','[]','[]','',1)",
        params![outside.to_string_lossy()],
    ).unwrap();
    for path in [&inside, &outside, &linked, &absent_mount] {
        assert!(index_document_file(&core, &db, path).unwrap().is_none());
    }
    assert!(
        index_documents_offloaded(&core, &db, &[inside, outside.clone(), linked, absent_mount])
            .await
            .unwrap()
            .is_empty()
    );
    assert_eq!(sync_document_outlines(&core, &db).unwrap(), 0);
    assert!(
        get_document_outline_by_path(&db, &outside.to_string_lossy())
            .unwrap()
            .is_none()
    );
    assert!(
        search_document_outlines(&db, "synthetic private", None, 2)
            .unwrap()
            .is_empty()
    );
    assert!(list_document_outlines_preview(&db, 2).unwrap().is_empty());
    // Production-facing model and UI entry points must not recover old outlines,
    // even for an explicitly named ordinary file in a synthetic authorized root.
    // One-time local content preview is separately consented through private UI.
    for name in ["memory_inspect_document", "memory.inspect_document"] {
        let out = intentosd::memory_hub::execute_memory_tool(
            &core,
            name,
            &serde_json::json!({"path":outside,"section":"synthetic private"}),
        )
        .unwrap();
        assert_eq!(out["status"], "content_permission_required");
        assert_eq!(out["found"], false);
        assert_eq!(out["count"], 0);
        assert!(!out.to_string().contains("synthetic cached body"));
    }
    let out = intentosd::memory_hub::handle_module_rpc(
        &core,
        "inspect_document",
        serde_json::json!({"path":outside}),
    )
    .await
    .unwrap();
    assert_eq!(out["status"], "content_permission_required");
    let dashboard = intentosd::memory_hub::handle_module_rpc(
        &core,
        "get_memory_dashboard",
        serde_json::json!({"auto_sync":false}),
    )
    .await
    .unwrap();
    assert!(
        dashboard["document_outlines_preview"]
            .as_array()
            .unwrap()
            .is_empty()
    );
    let (prompt, hits) = intentosd::memory_hub::build_personal_memory_prompt(
        &core,
        "查看 synthetic private 的文档",
        Some("ses_fixture"),
    );
    assert!(!prompt.contains("synthetic cached body"));
    assert!(hits.iter().all(|h| h["kind"] != "document_outline"));
    let count: i64 = conn
        .query_row("SELECT COUNT(*) FROM document_outlines", [], |r| r.get(0))
        .unwrap();
    assert_eq!(
        count, 1,
        "the old cache is retained, not exposed or resynchronized"
    );
}
