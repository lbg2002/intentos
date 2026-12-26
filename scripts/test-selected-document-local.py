#!/usr/bin/python3
"""Real private socket, temporary synthetic data only; no models or external service."""
import json, os, socket, subprocess, sys, tempfile, time, uuid, zipfile
from pathlib import Path
binary,repo=map(lambda p:Path(p).resolve(),sys.argv[1:3])
with tempfile.TemporaryDirectory(prefix="intentos-doc-local-",dir="/tmp") as td:
    tmp=Path(td);home=tmp/"home";home.mkdir();base=tmp/"base"
    xdg=tmp/"run";xdg.mkdir(mode=0o700)
    env={"HOME":str(home),"LANG":"C.UTF-8","PATH":"/usr/bin:/bin","XDG_RUNTIME_DIR":str(xdg)}
    env.update({k:str(home/s) for k,s in [("XDG_CONFIG_HOME","config"),("XDG_STATE_HOME","state"),("XDG_DATA_HOME","data"),("XDG_CACHE_HOME","cache")]})
    proc=subprocess.Popen([str(binary),"--no-web","--base-dir",str(base),"--repo-root",str(repo)],env=env,cwd=tmp,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        def rpc(method,**params):
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(10);sock.connect(str(path));sock.sendall((json.dumps(dict(id=uuid.uuid4().hex,method=method,params=params))+"\n").encode())
                envelope=json.loads(sock.makefile("rb").readline())
            assert envelope["ok"],envelope.get("error")
            return envelope["result"]
        for _ in range(200):
            paths=list(base.glob("**/ui.sock"))
            if paths:
                path=paths[0]
                try:rpc("prepare_selected_document_local",path=str(tmp/"none.txt"));break
                except OSError:pass
            time.sleep(.05)
        else:raise RuntimeError("daemon unavailable")
        w=base/"workspace";w.mkdir(exist_ok=True)
        text=w/"one.txt";text.write_text("ONLY_LOCAL_BODY_77\n"+"x"*7900)
        md=w/"chapters.md";md.write_text("# First\nfirst body\n## Second\nONLY_LOCAL_BODY_77 second body")
        doc=w/"chapters.docx";ns="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        with zipfile.ZipFile(doc,"w",zipfile.ZIP_DEFLATED) as z:
            z.writestr("word/document.xml",f'<w:document xmlns:w="{ns}"><w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Orbit</w:t></w:r></w:p><w:p><w:r><w:t>ONLY_LOCAL_BODY_77 docx</w:t></w:r></w:p></w:body></w:document>')
        def prep(p):return rpc("prepare_selected_document_local",path=str(p))
        def open_(t,yes=True,sec=None):return rpc("inspect_selected_document_local",token=t,confirmed=yes,section=sec)
        def ticket(p):
            r=prep(p);assert r["ok"] and r["status"]=="confirmation_required" and "ONLY_LOCAL_BODY_77" not in json.dumps(r),r
            return r["token"]
        t=ticket(text)
        assert open_(t,False)["status"]=="cancelled" and open_(t)["status"]=="expired_or_used"
        t=ticket(text);r=open_(t);assert r["ok"] and r["truncated"] and len(r["preview"])==6000 and r["preview"].startswith("ONLY_LOCAL_BODY_77")
        assert open_(t)["status"]=="expired_or_used"
        r=open_(ticket(md),sec="Second");assert r["sections"]==["First","Second"] and "first body" not in r["preview"] and "second body" in r["preview"]
        r=open_(ticket(doc),sec="Orbit");assert r["sections"]==["Orbit"] and "ONLY_LOCAL_BODY_77 docx" in r["preview"],r
        r=open_(ticket(md),sec="Does not exist");assert r["status"]=="section_not_found"
        t=ticket(md);md.write_text("# Revised\nnew version")
        assert open_(t)["status"]=="file_changed_or_access_revoked"
        other=home/"other.txt";other.write_text("not authorized");assert not prep(other)["ok"]
        pdf=w/"offline.pdf";pdf.write_bytes(b"fixture");assert prep(pdf)["status"]=="unsupported_format"
        t=ticket(text);rpc("update_authorized_directories",directories=[])
        assert not open_(t)["ok"] and not prep(text)["ok"]
        print("PASS private socket metadata, cancel/single-use, bounded TXT, MD section, compressed DOCX section, unavailable section, edited file, missing grant, unsupported PDF, revocation")
    finally:proc.terminate();proc.wait(timeout=10)
