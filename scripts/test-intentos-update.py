#!/usr/bin/env python3
"""Offline update security contracts using synthetic metadata/package bytes only."""
import hashlib
import io
import tarfile
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

p=Path(__file__).resolve().parents[1]/"desktop/settings/intentos_update.py"
spec=importlib.util.spec_from_file_location("intentos_update",p)
u=importlib.util.module_from_spec(spec); spec.loader.exec_module(u)

PKG=b"synthetic bytes, not an executable package"
NAME="intentos_0.2.0_amd64.deb"
DIGEST=hashlib.sha256(PKG).hexdigest()
SUMS=f"{DIGEST}  {NAME}\n".encode()
GOOD=dict(tag_name="v0.2.0",html_url=f"{u.PAGE}/tag/v0.2.0",draft=False,prerelease=False,assets=[
    dict(name=NAME,browser_download_url=f"{u.PAGE}/download/v0.2.0/{NAME}",state="uploaded",size=len(PKG),digest="sha256:"+DIGEST),
    dict(name="SHA256SUMS",browser_download_url=f"{u.PAGE}/download/v0.2.0/SHA256SUMS",state="uploaded",size=len(SUMS),digest="sha256:"+hashlib.sha256(SUMS).hexdigest())
])
INST=dict(mode="deb",version="0.1.0",arch="amd64")
def fetch(url,limit,cancel=None,*,expected=None,sink=None,progress=None):
    u._cancel(cancel)
    if url==u.API:
        return json.dumps(GOOD).encode()
    if url.endswith("/SHA256SUMS"):
        return SUMS
    if url.endswith("/"+NAME) and sink is not None:
        sink.write(PKG)
        if progress:
            progress(len(PKG),expected)
        return DIGEST
    raise AssertionError(url)
def check(meta=None,installed=None):
    return u._check(json.dumps(meta or GOOD).encode(),installed or INST,fetch=fetch)

class Security(unittest.TestCase):
    def test_release_and_channel_gates(self):
        self.assertEqual(check()["status"],"available")
        self.assertEqual(u._check(None,INST)["status"],"unavailable")
        for mode,version in (("user",None),("mixed","0.1.0"),("deb","0.1.0~qc"),("unknown",None)):
            self.assertEqual(check(installed=dict(mode=mode,version=version,arch="amd64"))["status"],"unversioned")
        for version in ("0.2.0","0.3.0","9.9.9"):
            self.assertEqual(check(installed=dict(mode="deb",version=version,arch="amd64"))["status"],"current")
        for mutate in (lambda x:x.update(draft=True),lambda x:x.update(prerelease=True),lambda x:x.pop("draft"),lambda x:x.update(html_url="https://other.invalid/"),
                       lambda x:x.update(tag_name="v0.2.0-rc.1"),
                       lambda x:x["assets"][0].update(browser_download_url="https://other.invalid/package"),
                       lambda x:x["assets"][0].update(state="new"),lambda x:x["assets"][0].update(size=u.MAX_PACKAGE+1),
                       lambda x:x["assets"].append(x["assets"][0]),lambda x:x["assets"][0].update(digest="sha256:"+"a"*64)):
            x=json.loads(json.dumps(GOOD));mutate(x)
            with self.assertRaises(u.UpdateError):check(x)

    def test_download_never_installs_and_never_trusts_stale_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)/"cache"
            kwargs=dict(installed=INST,fetch=fetch,cache=cache,inspect=lambda path:("intentos","0.2.0","amd64"))
            c=check(); c["_package"]["url"]="https://other.invalid/"
            got=u._download_checked(c,**kwargs)
            self.assertEqual(got.read_bytes(),PKG)
            self.assertEqual(got.stat().st_mode&0o777,0o600)
            self.assertEqual(got.parent.stat().st_mode&0o777,0o700)
            before=set(cache.iterdir())
            for edited in (dict(c,_sha256="a"*64),dict(c,version="0.3.0"),dict(c,asset="x.deb")):
                with self.assertRaises(u.UpdateError):u._download_checked(edited,**kwargs)
            self.assertEqual(set(cache.iterdir()),before)
            for field in (("other","0.2.0","amd64"),("intentos","0.3.0","amd64"),("intentos","0.2.0","arm64")):
                with self.assertRaises(u.UpdateError):u._download_checked(c,**dict(kwargs,inspect=lambda path:field))
            def bad_fetch(url,*a,**kw):
                response=fetch(url,*a,**kw)
                return "a"*64 if kw.get("sink") is not None else response
            with self.assertRaises(u.UpdateError):u._download_checked(c,**dict(kwargs,fetch=bad_fetch))
            self.assertEqual(set(cache.iterdir()),before)
            stop=threading.Event();stop.set()
            with self.assertRaises(u.UpdateError):u._download_checked(c,stop,**kwargs)
            self.assertEqual(set(cache.iterdir()),before)

    def test_user_candidate_floor_and_verified_user_tar(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            ver="0.2.0"; arch="amd64"
            stem=f"intentos_{ver}_{arch}_user"; name=stem+".tar.gz"
            p=root/name
            def fixture(path,unsafe=False):
                with tarfile.open(path,"w:gz") as stream:
                    for rel,data in {
                        "bin/intentosd":b"fixture", "bin/intentosctl":b"fixture",
                        "desktop/settings/intentos-settings.py":b"#fixture", "scripts/install-user.py":b"#fixture",
                        "intentos-release.json":json.dumps(dict(version_base=ver,version=ver,channel="release",arch=arch,source_commit="a"*40)).encode(),
                    }.items():
                        entry=tarfile.TarInfo(stem+"/"+rel);entry.size=len(data);stream.addfile(entry,io.BytesIO(data))
                    if unsafe:
                        entry=tarfile.TarInfo(stem+"/wrong");entry.type=tarfile.SYMTYPE;entry.linkname="elsewhere";stream.addfile(entry)
            fixture(p);payload=p.read_bytes();h=hashlib.sha256(payload).hexdigest();sm=f"{h}  {name}\n".encode()
            m=json.loads(json.dumps(GOOD))
            m["assets"][0].update(name=name,browser_download_url=f"{u.PAGE}/download/v{ver}/{name}",size=len(payload),digest="sha256:"+h)
            m["assets"][1].update(size=len(sm),digest="sha256:"+hashlib.sha256(sm).hexdigest())
            def get(url,*a,**kw):
                if url==u.API:return json.dumps(m).encode()
                if url.endswith("/SHA256SUMS"):return sm
                if url.endswith("/"+name):
                    kw["sink"].write(payload);return h
                raise AssertionError(url)
            inst=dict(mode="user",version="0.1.0",arch=arch,channel="candidate")
            c=u._check(get(u.API),inst,fetch=get);self.assertEqual(c["status"],"available")
            self.assertEqual(u._check(get(u.API),dict(inst,version="0.2.0"),fetch=get)["status"],"current")
            self.assertEqual(u._check(get(u.API),dict(inst,version=None),fetch=get)["status"],"unversioned")
            dest=u._download_checked(c,installed=inst,fetch=get,cache=root/"cache",inspect=lambda path:None)
            self.assertEqual(dest.read_bytes(),payload)
            fixture(p,unsafe=True)
            with self.assertRaises(u.UpdateError):u._inspect_user_archive(p,ver,arch)
            with self.assertRaises(u.UpdateError):u._inspect_user_archive(dest,ver,"arm64")

    def test_exact_download_origin(self):
        for bad in ("https://api.github.com.evil.invalid/repos/lbg2002/intentos/releases/latest","https://github.com/lbg2002/intentos/releases/download/v0.2.0/unknown.deb","https://github.com/lbg2002/intentos/releases/download/v0.2.0/"+NAME+"?next=https://evil.invalid/"):
            with self.assertRaises(u.UpdateError):u._fetch(bad,100)
        self.assertTrue(u._cdn_url("https://release-assets.githubusercontent.com/file?id=123"))
        for bad in ("http://release-assets.githubusercontent.com/x","https://release-assets.githubusercontent.com.evil.invalid/x","https://u@release-assets.githubusercontent.com/x","https://release-assets.githubusercontent.com:8443/x"):
            self.assertFalse(u._cdn_url(bad))

if __name__=="__main__":
    unittest.main()
