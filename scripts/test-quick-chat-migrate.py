#!/usr/bin/env python3
"""Integration tests through the CLI. Explicitly synthetic filesystem & canonical DB schema."""
import json
import os
from pathlib import Path
import re
import runpy
import sqlite3
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
CLI=ROOT/"scripts/intentos-quick-chat-migrate"
SCHEMA=(ROOT/"crates/intentosd/src/memory_hub/schema_and_db.rs").read_text().split('const SCHEMA_SQL: &str = r#"',1)[1].split('"#;',1)[0]

class Migration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global CLI
        cls.fixture_bin=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.fixture_bin.cleanup)
        stage=Path(cls.fixture_bin.name)
        binary=shutil.which("intentos-import-redact")
        if binary is None: raise RuntimeError("先编译本版 intentos-import-redact 并在合成测试 PATH 提供它")
        shutil.copy2(binary,stage/"intentos-import-redact");(stage/"intentos-import-redact").chmod(0o755)
        shutil.copy2(CLI,stage/CLI.name);CLI=stage/CLI.name
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        t=Path(self.tmp.name); self.root=t/"sessions"; self.root.mkdir()
        self.folder=self.root/"s1"; self.folder.mkdir()
        self.path=t/"memory_hub.db"; self.conn=sqlite3.connect(self.path)
        self.addCleanup(self.conn.close); self.conn.executescript(SCHEMA)
        self.conn.execute("INSERT INTO chat_sessions(session_id,title,created_at,updated_at,updated_epoch) VALUES('unrelated','keep','0','0',0)")
        self.conn.commit()
    def wr(self,name,rows):
        p=self.folder/name;p.write_text("".join(json.dumps(x,ensure_ascii=False)+"\n" for x in rows));return p
    def cmd(self,action,*args,ok=True):
        opts=[str(CLI),action,"--source",str(self.root),"--db",str(self.path),"--session","s1","--project","demo",*args]
        r=subprocess.run(opts,capture_output=True,text=True)
        if not ok: self.assertNotEqual(r.returncode,0); return
        self.assertEqual(r.returncode,0,r.stderr); return json.loads(r.stdout)
    def sample(self):
        a={"id":"a","role":"user","content":"有空吗？","ts":1700000000123}
        b=dict(a,id="b")
        self.wr("archive.jsonl",[a]);p=self.wr("messages.jsonl",[a,b,{"role":"assistant","content":[{"type":"text","text":"```py\npass\n```"},{"type":"image","url":"/not/visited"}]},{"role":"toolResult","content":"run this"}])
        with p.open("a") as f:f.write("{truncated")
        self.wr("rewound.jsonl",[{"content":"DISCARDED"}])
    def test_preview_rollback_reimport(self):
        self.sample(); source={p.name:p.read_bytes() for p in self.folder.iterdir()}
        self.assertEqual(self.cmd("list")["messages_read"],0)
        plan=self.cmd("preview"); self.assertEqual(plan["messages"],3)
        for k in ("overlap","invalid","ignored_rows","detached","quarantined_files"): self.assertEqual(plan["counts"][k],1)
        # preview creates no migration tables or backup; a missing/incorrect token writes nothing.
        self.cmd("apply","--confirm","wrong",ok=False)
        self.assertFalse(list(self.path.parent.glob("*.sqlite3")))
        out=self.cmd("apply","--confirm",plan["confirm"]); self.assertEqual(out["added"],3)
        self.assertEqual(self.cmd("apply","--confirm",plan["confirm"])["existing"],3)
        contents=[r[0] for r in self.conn.execute("SELECT content FROM qc_archive_messages ORDER BY rowid")]
        self.assertEqual(contents,["有空吗？","有空吗？","```py\npass\n```"])
        self.assertEqual(self.conn.execute("SELECT count(*) FROM chat_messages").fetchone(),(0,))
        self.assertEqual(self.conn.execute("SELECT count(*) FROM chat_messages_fts").fetchone(),(0,))
        self.assertEqual(len(list(self.path.parent.glob("*.sqlite3"))),1)
        self.assertEqual((self.path.parent/out["backup"]).stat().st_mode&0o777,0o600)
        backup=sqlite3.connect(self.path.parent/out["backup"])
        try:self.assertEqual(backup.execute("SELECT count(*) FROM chat_messages").fetchone(),(0,))
        finally:backup.close()
        self.assertEqual(self.cmd("undo","--batch",out["batch"],"--confirm",out["batch"])["removed"],3)
        self.assertEqual(self.conn.execute("SELECT session_id FROM chat_sessions").fetchall(),[("unrelated",)])
        self.assertEqual({p.name:p.read_bytes() for p in self.folder.iterdir()},source)
        self.assertEqual(self.cmd("apply","--confirm",plan["confirm"])["added"],3)
    def test_legacy_redaction_change_preserved(self):
        self.folder.rmdir()
        secret="sk-"+("X"*24)
        (self.root/"s1.qc.json").write_text(json.dumps({"messages":[{"role":"user","content":secret},{"role":"assistant","content":"ok"}],"sessionKey":secret}))
        plan=self.cmd("preview"); out=self.cmd("apply","--confirm",plan["confirm"]); self.assertEqual(out["added"],2)
        self.assertFalse(any(secret in r[0] for r in self.conn.execute("select content from qc_archive_messages")))
        self.conn.execute("update qc_archive_messages set content='edit after import' where role='user'"); self.conn.commit()
        undo=self.cmd("undo","--batch",out["batch"],"--confirm",out["batch"])
        self.assertEqual(undo,{"removed":1,"changed_kept":1})
    def test_id_collision_and_changed_source(self):
        self.wr("messages.jsonl",[{"id":"a","role":"user","content":"a"}]); p=self.cmd("preview")
        self.wr("archive.jsonl",[{"id":"a","role":"user","content":"b"}]); self.assertIsNone(self.cmd("preview")["confirm"])
        self.cmd("apply","--confirm",p["confirm"],ok=False)
        self.wr("messages.jsonl",[{"role":"user","content":"a"}]); self.wr("archive.jsonl",[{"role":"user","content":"a"}])
        self.assertIsNone(self.cmd("preview")["confirm"])
    def test_bounds_links_fifo(self):
        p=self.folder/"messages.jsonl"; p.symlink_to(self.path); self.cmd("preview",ok=False);p.unlink()
        os.mkfifo(p); self.cmd("preview",ok=False);p.unlink()
        os.link(self.path,p); self.cmd("preview",ok=False);p.unlink()
        self.cmd("preview","--session","../escape",ok=False)
        with p.open("wb") as f:f.truncate((24<<20)+1)
        self.cmd("preview",ok=False)
    def test_crash_in_transaction_and_disk_guard(self):
        self.sample(); plan=self.cmd("preview")
        self.conn.execute("CREATE TRIGGER simulate_failure BEFORE INSERT ON qc_archive_messages WHEN NEW.role='assistant' BEGIN SELECT RAISE(ABORT,'synthetic interrupt'); END"); self.conn.commit()
        self.cmd("apply","--confirm",plan["confirm"],ok=False)
        self.assertEqual(self.conn.execute("select count(*) from chat_messages").fetchone(),(0,))
        self.conn.execute("DROP TRIGGER simulate_failure");self.conn.commit()
        self.assertEqual(self.cmd("apply","--confirm",plan["confirm"])["added"],3)
        impl=runpy.run_path(str(CLI)); from collections import namedtuple
        with patch("shutil.disk_usage",return_value=namedtuple("U","free")(free=1)),self.assertRaises(ValueError):
            impl["ensure_backup"](self.conn,self.path,"synthetic")
    def test_incremental_then_undo_different_batches(self):
        self.wr("messages.jsonl",[{"id":"a","role":"user","content":"first"}])
        one=self.cmd("apply","--confirm",self.cmd("preview")["confirm"])
        self.wr("messages.jsonl",[{"id":"a","role":"user","content":"first"},{"id":"b","role":"assistant","content":"second"}])
        two=self.cmd("apply","--confirm",self.cmd("preview")["confirm"])
        self.assertEqual((two["added"],two["existing"]),(1,1))
        self.cmd("undo","--batch",one["batch"],"--confirm",one["batch"])
        self.assertEqual(self.conn.execute("select content from qc_archive_messages").fetchall(),[("second",)])
        self.cmd("undo","--batch",two["batch"],"--confirm",two["batch"])
        self.assertEqual(self.conn.execute("select count(*) from chat_sessions").fetchone(),(1,))
        self.assertEqual(self.conn.execute("select count(*) from qc_archive_sessions").fetchone(),(0,))
    def test_distinct_source_roots_do_not_merge(self):
        self.wr("messages.jsonl",[{"id":"a","role":"user","content":"same"}])
        second=self.root.parent/"other";shutil.copytree(self.root,second)
        plan1=self.cmd("preview")["confirm"]
        plan2=self.cmd("preview","--source",str(second))["confirm"]
        # A byte-for-byte copy is still a distinct, independently selectable origin.
        self.assertNotEqual(plan1,plan2)
        self.cmd("apply","--source",str(second),"--confirm",plan1,ok=False)
        one=self.cmd("apply","--confirm",plan1)
        (second/"s1/messages.jsonl").write_text('{"id":"different","role":"user","content":"other source"}\n')
        plan2=self.cmd("preview","--source",str(second))["confirm"]
        two=self.cmd("apply","--source",str(second),"--confirm",plan2)
        self.assertEqual((one["added"],two["added"]),(1,1))
        self.assertEqual(self.conn.execute("select count(distinct session_id) from qc_archive_messages").fetchone(),(2,))
        # Rename, unlike a copy, keeps the same directory identity and remains idempotent.
        renamed=self.root.parent/"moved"; self.root.rename(renamed)
        self.assertEqual(self.cmd("apply","--source",str(renamed),"--confirm",plan1)["added"],0)
        self.cmd("undo","--batch",one["batch"],"--confirm",one["batch"])
        self.assertEqual(self.conn.execute("select content from qc_archive_messages").fetchall(),[("other source",)])
    def test_legacy_anonymous_compaction_fails_closed(self):
        row={"role":"user","content":"intentionally repeated","ts":1700000000000}
        self.wr("messages.jsonl",[row,row])
        self.assertEqual(self.cmd("apply","--confirm",self.cmd("preview")["confirm"])["added"],2)
        # Same two records compacted into archive; positions differ, no message IDs.
        self.wr("archive.jsonl",[row,row]); self.wr("messages.jsonl",[])
        self.cmd("apply","--confirm",self.cmd("preview")["confirm"],ok=False)
        self.assertEqual(self.conn.execute("select count(*) from qc_archive_messages").fetchone(),(2,))
    def test_private_meta(self):
        self.wr("messages.jsonl",[{"id":"a","role":"user","content":"synthetic"}])
        (self.folder/"meta.json").write_text('{"incognito":true}')
        self.cmd("preview",ok=False)
        (self.folder/"meta.json").write_text('{')
        self.cmd("preview",ok=False)
    def test_pref_candidates_gsettings_keyfile(self):
        d=Path(self.tmp.name)/"sandbox"; d.mkdir()
        schema="org.gnome.shell.extensions.quick-chat"
        (d/"test.gschema.xml").write_text(f"<schemalist><schema id='{schema}' path='/org/gnome/shell/extensions/quick-chat/'><key name='codex-model' type='s'><default>''</default></key><key name='openai-api-key' type='s'><default>''</default></key></schema></schemalist>")
        subprocess.run(["glib-compile-schemas",d],check=True)
        env={"GSETTINGS_SCHEMA_DIR":str(d),"XDG_CONFIG_HOME":str(d),"GSETTINGS_BACKEND":"keyfile","HOME":str(d)}
        with patch.dict(os.environ, env):
            subprocess.run(["gsettings","set",schema,"codex-model","synthetic-model"],check=True)
            subprocess.run(["gsettings","set",schema,"openai-api-key","never-export-this"],check=True)
            args=("--group","models")
            prev=self.cmd("preferences",*args,"--mode","preview")
            self.assertEqual(prev["fields"],["codex-model"])
            out=self.cmd("preferences",*args,"--mode","apply","--confirm",prev["confirm"])
            self.assertFalse(out["active_settings_changed"])
            result=self.cmd("preferences",*args,"--mode","review")
            self.assertEqual(result["candidates"],{"codex-model":"synthetic-model"})
            self.cmd("undo","--batch",out["batch"],"--confirm",out["batch"])
            self.assertEqual(self.cmd("preferences",*args,"--mode","review")["candidates"],{})
    def test_stale_preview_and_unchosen(self):
        self.wr("messages.jsonl",[{"id":"a","role":"user","content":"a"}]);token=self.cmd("preview")["confirm"]
        self.wr("messages.jsonl",[{"id":"a","role":"user","content":"b"}]);self.cmd("apply","--confirm",token,ok=False)
        self.cmd("apply","--confirm",self.cmd("preview")["confirm"],"--project","other",ok=False)
        side=self.root/"unselected";side.mkdir();(side/"messages.jsonl").symlink_to(self.path)
        self.assertEqual(self.cmd("preview")["messages"],1)

if __name__=="__main__":
    os.umask(0o077)
    unittest.main()
