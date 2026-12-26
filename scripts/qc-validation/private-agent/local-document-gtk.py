"""Actual resource-page GTK controls + native local daemon RPC, synthetic files only."""
import os
from pathlib import Path
import runpy
import sys
import time
import zipfile
from xml.sax.saxutils import escape

assert os.getenv("QC_ASSISTANT_REAL_FIXTURE") == "1" and Path.home() == Path("/lab/home")
base = Path(os.environ["INTENTOS_BASE_DIR"])
assert base == Path("/lab/base") and (base / ".fixture").is_file()
root = Path("/source")
sys.path.insert(0, str(root / "desktop/settings"))
from gi import require_version
require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk
src = runpy.run_path(str(root / "desktop/settings/intentos-settings.py"), run_name="local_doc_ui_fixture")
g = src["run_settings_ui"].__globals__
ui = g["call_ui_rpc"]
allowed = Path.home() / "local-doc-fixture"
allowed.mkdir(exist_ok=True)
outside = Path.home() / "denied-doc.txt"
outside.write_text("OUTSIDE_FORBIDDEN")
md = allowed / "fixture.md"
md.write_text("# Alpha\nALPHA_LOCAL_BODY\n\n## Beta\nBETA_LOCAL_BODY\n")
txt = allowed / "fixture.txt"
txt.write_text("PLAIN_LOCAL_BODY\n")
pdf = allowed / "fixture.pdf"
pdf.write_bytes(b"%PDF-1.0 synthetic unsupported")
docx = allowed / "fixture.docx"
with zipfile.ZipFile(docx, "w", compression=zipfile.ZIP_DEFLATED) as z:
    z.writestr("word/document.xml", """<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Fixture heading</w:t></w:r></w:p>
<w:p><w:r><w:t>DOCX_LOCAL_BODY</w:t></w:r></w:p></w:body></w:document>""")
    z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
link = allowed / "fixture-link.txt"
link.symlink_to(outside)
def inner(ans):
    return ans.get("result", {}) if ans.get("ok") is True else {}
def denied(ans):
    return inner(ans).get("ok") is not True
def spin(predicate, seconds=10):
    ctx=GLib.MainContext.default()
    end=time.monotonic()+seconds
    while time.monotonic() < end:
        while ctx.pending(): ctx.iteration(False)
        if predicate(): return
        time.sleep(.02)
    raise AssertionError("UI timeout")
def proof(app, win, stack):
    assert ui("update_authorized_directories", {"directories":[str(allowed)]}).get("ok")
    win.present(); stack.set_visible_child_name("resources")
    w=app._local_document_card._document_controls
    st=w["state"]
    def view():
        b=w["preview"]
        return b.get_text(b.get_start_iter(), b.get_end_iter(), False)
    def select(p, phase="reviewing"):
        w["select_path"](str(p)); spin(lambda:st["phase"]==phase)
    def deny(p):
        select(p,"idle")
        assert st["token"] is None and not view()
    def grant():
        w["approve"].emit("clicked")
        spin(lambda:st["phase"] in ("displayed","idle"))
        assert st["phase"]=="displayed",w["status"].get_text()
    def clear():
        w["clear"].emit("clicked")
        assert st["phase"]=="idle" and not view()
    assert st["phase"]=="idle" and not view()
    # No authorization implied by prior directory permission.
    w["choose"].emit("clicked")
    spin(lambda:st["chooser"] is not None)
    chooser=st["chooser"]
    # The desktop portal delegates actual selection to a separate process.
    # Isolate that UI and test cancel; inject the synthetic path into the same
    # post-selection function for verified consent controls / real core reads.
    chooser.emit("response", Gtk.ResponseType.CANCEL)
    spin(lambda:st["chooser"] is None)
    assert st["phase"]=="idle" and not view()
    select(md); assert w["confirm_area"].get_visible() and not view()
    old=st["token"]
    w["reject"].emit("clicked"); assert st["phase"]=="idle" and not view()
    # Wait for the actual core cancellation receipt before replaying the token.
    spin(lambda:"核心已确认票据失效" in w["status"].get_text())
    assert denied(ui("inspect_selected_document_local", {"token":old,"confirmed":True}))
    deny(outside); deny(link); deny(pdf)
    select(md); token=st["token"]; grant()
    assert "ALPHA_LOCAL_BODY" in view() and "BETA_LOCAL_BODY" in view()
    assert not w["confirm_area"].get_visible()
    assert denied(ui("inspect_selected_document_local", {"token":token,"confirmed":True}))
    assert st["headings"], view()
    i=next(i for i,s in enumerate(st["headings"]) if "Beta" in s)
    w["sections"].set_selected(i); w["read_section"].emit("clicked")
    spin(lambda:st["phase"] in ("reviewing","idle"))
    assert st["phase"] == "reviewing", (st["phase"], w["status"].get_text())
    assert not view() and st["section"] and "Beta" in st["section"]
    grant(); assert "BETA_LOCAL_BODY" in view() and "ALPHA_LOCAL_BODY" not in view()
    clear()
    select(txt); grant(); assert "PLAIN_LOCAL_BODY" in view(); clear()
    select(docx); grant(); assert "DOCX_LOCAL_BODY" in view(); clear()
    select(txt); txt.rename(allowed / "old.txt");txt.write_text("REPLACED_NO_AUTH")
    w["approve"].emit("clicked");spin(lambda:st["phase"]=="idle")
    assert not view()
    select(md); assert ui("update_authorized_directories", {"directories":[]}).get("ok")
    w["approve"].emit("clicked");spin(lambda:st["phase"]=="idle")
    assert not view()
    assert not app.css_errors,app.css_errors
    print("PASS actual GTK/core: no read before confirm, cancel and replay denial, outside/symlink/PDF denied, local TXT/Markdown/DOCX, exact section one-shot, changed inode and revoked root refusal.")
sys.exit(src["run_settings_ui"](smoke_ui=True,inspect_ui=proof))
