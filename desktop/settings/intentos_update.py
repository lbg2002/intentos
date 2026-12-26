"""Opt-in official releases, verified download and explicit background installation."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

REPO = "lbg2002/intentos"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases"
MAX_META = 512 * 1024
MAX_PACKAGE = 128 * 1024 * 1024
MAX_SUMS = 64 * 1024
CDN = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
ARCHES = {"x86_64": "amd64", "aarch64": "arm64"}


class UpdateError(RuntimeError):
    pass


def _command(args):
    # No shell. A fixed on-machine package metadata reader, never an installer.
    result = subprocess.run(args, capture_output=True, text=True, timeout=6, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def _semver(raw):
    m = re.fullmatch(r"(?:v)?(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})", raw or "")
    return tuple(map(int, m.groups())) if m else None


def _deb_version(raw, marker=Path("/usr/share/doc/intentos/SOURCE_COMMIT")):
    """Accept an official version or our own source-bound candidate, never arbitrary suffixes."""
    if _semver(raw):
        return raw, "release"
    m = re.fullmatch(r"([0-9]+\.[0-9]+\.[0-9]+)\+qc\.([a-f0-9]{12})", raw or "")
    if not m or not _semver(m.group(1)):
        return None, None
    try:
        if marker.is_symlink() or not marker.is_file() or marker.stat().st_size > 128:
            return None, None
        sha = marker.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None, None
    if not re.fullmatch(r"[a-f0-9]{40}", sha) or sha[:12] != m.group(2):
        return None, None
    return m.group(1), "candidate"

def installed_state():
    """Identify this install, not merely an unrelated package/core version."""
    data = Path(os.environ.get("XDG_DATA_HOME", Path.home()/".local/share"))
    user = data / "intentos-install" / "current"
    source = Path(__file__).resolve()
    arch = ARCHES.get(os.uname().machine)
    try:
        row = _command(["/usr/bin/dpkg-query", "-W", "-f=${db:Status-Status} ${Version} ${Architecture}", "intentos"])
    except (OSError, subprocess.SubprocessError):
        row = None
    fields = (row or "").split()
    deb = len(fields)==3 and fields[0]=="installed"
    has_user = user.is_dir()
    if has_user and deb:
        return dict(mode="mixed", version=None, display="用户安装与 DEB 并存；请先确认所用渠道", arch=arch)
    if has_user and source.is_relative_to(user.resolve()):
        marker=user.resolve()/"intentos-release.json"
        try:
            if marker.is_symlink() or marker.stat().st_size>4096:
                raise ValueError()
            meta=json.loads(marker.read_text())
            if not _semver(meta.get("version_base")) or meta.get("arch")!=arch or not re.fullmatch("[a-f0-9]{40}",meta.get("source_commit","")) or meta.get("channel") not in ("candidate","release"):
                raise ValueError()
            expected=meta["version_base"] if meta["channel"]=="release" else f"{meta['version_base']}+qc.{meta['source_commit'][:12]}"
            if meta.get("version")!=expected:
                raise ValueError()
            return dict(mode="user",version=meta["version_base"],display="用户安装 · "+expected+" · "+meta["source_commit"][:12],arch=arch,channel=meta["channel"])
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            return dict(mode="user", version=None, display="用户安装 · 未知构建版本", arch=arch)

    if deb and source.is_relative_to(Path("/usr/share/intentos")) and fields[2]==arch:
        version, channel = _deb_version(fields[1])
        return dict(mode="deb", version=version, display=f"DEB · {fields[1]}", arch=arch, channel=channel)
    return dict(mode="unknown", version=None, display="开发/未知安装 · 未知正式版本", arch=arch)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise UpdateError("更新操作已取消")


def _cdn_url(url):
    p = urllib.parse.urlsplit(url)
    return (p.scheme=="https" and p.netloc in CDN and not p.fragment
            and p.path.startswith("/") and len(url)<=8192)


def _fetch(url, limit, cancel=None, *, expected=None, sink=None, progress=None):
    """Allow no redirect for metadata; a single HTTPS release-asset CDN redirect otherwise."""
    if url != API and not re.fullmatch(r"https://github\.com/lbg2002/intentos/releases/download/v[0-9]+\.[0-9]+\.[0-9]+/(?:SHA256SUMS|intentos_[0-9]+\.[0-9]+\.[0-9]+_(?:amd64|arm64)(?:\.deb|_user\.tar\.gz))", url):
        raise UpdateError("拒绝非固定官方发行地址")
    opener = urllib.request.build_opener(_NoRedirect)
    start = time.monotonic()
    for attempt in range(2):
        _cancel(cancel)
        req=urllib.request.Request(url, headers={
            "User-Agent":"IntentOS-Release-Check", "Accept":"application/vnd.github+json" if url==API else "application/octet-stream",
            "Accept-Encoding":"identity"
        })
        try:
            response=opener.open(req, timeout=6)
        except urllib.error.HTTPError as e:
            if e.code==404 and url==API:
                e.close()
                return None
            if e.code in (301,302,303,307,308) and attempt==0 and url!=API:
                target=e.headers.get("Location") or ""
                e.close()
                if _cdn_url(target):
                    url=target
                    continue
            code=e.code
            e.close()
            raise UpdateError(f"GitHub 更新请求被拒绝（HTTP {code}）") from None
        except (OSError, urllib.error.URLError):
            raise UpdateError("无法连接固定 GitHub 更新源，请检查网络") from None
        with response as r:
            if r.status!=200 or r.url!=url or r.headers.get("Content-Encoding","identity")!="identity":
                raise UpdateError("未知响应来源或编码")
            try:
                size=int(r.headers.get("Content-Length","0"))
            except ValueError:
                raise UpdateError("无效大小") from None
            if size<0 or size>limit or (expected is not None and size and size!=expected):
                raise UpdateError("响应大小超限或与官方记录不一致")
            total=0
            parts=[]
            digest=hashlib.sha256()
            while True:
                _cancel(cancel)
                if time.monotonic()-start>90:
                    raise UpdateError("下载超时")
                try:
                    block=r.read1(min(65536, limit-total+1))
                except (OSError, urllib.error.URLError):
                    raise UpdateError("下载中断") from None
                if not block:
                    break
                total+=len(block)
                if total>limit or (expected is not None and total>expected):
                    raise UpdateError("响应超过声明大小")
                digest.update(block)
                if sink is None:
                    parts.append(block)
                else:
                    sink.write(block)
                    if progress:
                        progress(total,expected or size)
            _cancel(cancel)
            if expected is not None and total!=expected or size and total!=size:
                raise UpdateError("下载不完整")
            return digest.hexdigest() if sink is not None else b"".join(parts)
    raise UpdateError("拒绝重定向链")


def _asset(assets, name, tag, limit):
    matches=[a for a in assets if isinstance(a,dict) and a.get("name")==name]
    if len(matches)!=1:
        raise UpdateError(f"缺少唯一的官方资产 {name}")
    a=matches[0]
    url=f"{PAGE}/download/{tag}/{name}"
    if (a.get("browser_download_url")!=url or type(a.get("size")) is not int
            or not 0<a["size"]<=limit or a.get("state")!="uploaded"):
        raise UpdateError("官方资产地址、状态或大小异常")
    digest = a.get("digest")
    if digest is not None and (not isinstance(digest,str) or not re.fullmatch(r"sha256:[a-fA-F0-9]{64}",digest)):
        raise UpdateError("未知官方摘要格式")
    return dict(name=name,url=url,size=a["size"],digest=digest.lower()[7:] if digest else None)


def _check(data, installed, *, cancel=None, fetch=_fetch):
    common=dict(version=None,page=PAGE,asset=None)
    def result(status,message,**kwargs):
        return dict(common, status=status,message=message) | kwargs
    if data is None:
        return result("unavailable","GitHub 目前没有可读取的正式版本，当前安装保持不变。")
    try:
        m=json.loads(data)
    except (TypeError,ValueError,RecursionError):
        raise UpdateError("无法解析正式发行信息") from None
    if not isinstance(m,dict) or m.get("draft") is not False or m.get("prerelease") is not False:
        raise UpdateError("不接受草稿或预览版本")
    tag=m.get("tag_name")
    if not isinstance(tag,str) or not tag.startswith("v") or not _semver(tag) or m.get("html_url")!=f"{PAGE}/tag/{tag}":
        raise UpdateError("正式版本标记或仓库不匹配")
    ver=tag[1:]
    out=dict(status="unversioned",message="暂无可验证的当前正式版本或安装渠道；不下载或降级。",version=ver,page=f"{PAGE}/tag/{tag}",asset=None)
    current=_semver(installed.get("version"))
    if installed.get("mode") not in ("deb","user") or not current or installed.get("arch") not in ARCHES.values():
        return out
    if _semver(ver)<=current:
        out.update(status="current",message="没有更高的正式版本；不安装旧版或同版。")
        return out
    assets=m.get("assets")
    if not isinstance(assets,list):
        raise UpdateError("发行资产列表不受支持")
    name=f"intentos_{ver}_{installed['arch']}"+(".deb" if installed["mode"]=="deb" else "_user.tar.gz")
    package=_asset(assets,name,tag,MAX_PACKAGE)
    sums=_asset(assets,"SHA256SUMS",tag,MAX_SUMS)
    sum_bytes=fetch(sums["url"],MAX_SUMS,cancel,expected=sums["size"])
    if sums["digest"] and hashlib.sha256(sum_bytes).hexdigest()!=sums["digest"]:
        raise UpdateError("SHA256SUMS 自身摘要不符")
    try:
        lines=sum_bytes.decode("ascii").splitlines()
    except UnicodeError:
        raise UpdateError("校验清单不是 ASCII") from None
    matches=[]
    for line in lines:
        match=re.fullmatch(r"([a-fA-F0-9]{64})[ \t]+\*?([^/\\\s]+)",line.strip())
        if match and match[2]==name:
            matches.append(match[1].lower())
    if len(matches)!=1 or (package["digest"] and matches[0]!=package["digest"]):
        raise UpdateError("官方资产 SHA256 不唯一或来源不一致")
    body = m.get("body")
    notes = body.strip() if isinstance(body, str) else ""
    out.update(status="available", message="确认后将自动下载、校验并安装。",
               asset=name, _package=package, _sha256=matches[0], _installed=dict(installed),
               notes=notes[:12000] or "此版本未提供更新说明。",
               _notes_digest=hashlib.sha256(notes.encode("utf-8", "replace")).hexdigest())
    return out


def check_update(installed=None,cancel=None):
    _cancel(cancel)
    return _check(_fetch(API,MAX_META,cancel), installed or installed_state(), cancel=cancel)


def _download_checked(checked,cancel=None,progress=None,*,installed,fetch,cache,inspect):
    # Never trust an earlier mutable UI dictionary to specify asset/URL/hash.
    fresh=_check(fetch(API,MAX_META,cancel),installed,cancel=cancel,fetch=fetch)
    if fresh["status"]!="available" or checked.get("version")!=fresh["version"] or checked.get("asset")!=fresh["asset"] or any(
            checked.get(key) != fresh[key] for key in ("_sha256", "_notes_digest", "_installed")):
        raise UpdateError("正式发行或安装状态已变化；请重新检查并确认")
    pkg=fresh["_package"]
    cache.mkdir(mode=0o700,parents=True,exist_ok=True)
    st=cache.stat()
    if cache.is_symlink() or st.st_uid!=os.getuid() or st.st_mode&0o077 or not cache.is_dir():
        raise UpdateError("更新缓存目录权限不安全")
    if shutil.disk_usage(cache).free < pkg["size"] + 16*1024*1024:
        raise UpdateError("更新缓存空间不足")
    with tempfile.TemporaryDirectory(prefix="verify-",dir=cache) as temp:
        tmp=Path(temp)/pkg["name"]
        with tmp.open("xb") as stream:
            tmp.chmod(0o600)
            digest=fetch(pkg["url"],MAX_PACKAGE,cancel,expected=pkg["size"],sink=stream,progress=progress)
        if digest!=fresh["_sha256"] or tmp.stat().st_size!=pkg["size"]:
            raise UpdateError("文件 SHA256 或大小校验失败；未保留下载")
        _cancel(cancel)
        if installed["mode"]=="user":
            _inspect_user_archive(tmp,fresh["version"],installed["arch"],cancel)
        elif tuple(inspect(tmp))!=("intentos",fresh["version"],installed["arch"]):
            raise UpdateError("DEB 包名、版本或架构与本机不匹配")
        _cancel(cancel)
        # No replacement of a prior verified artifact; independent 0700 directory.
        dest=Path(tempfile.mkdtemp(prefix=f"v{fresh['version']}-",dir=cache)) / pkg["name"]
        os.replace(tmp,dest)
    return dest


class _BoundedArchive:
    def __init__(self, raw, cancel):
        self.raw, self.cancel, self.total = raw,cancel,0
        self.start=time.monotonic()

    def read(self, size):
        _cancel(self.cancel)
        if size<0 or size>1024*1024 or self.total+size>384*1024*1024 or time.monotonic()-self.start>30:
            raise UpdateError("用户包解压检查超限")
        data=self.raw.read(size)
        self.total+=len(data)
        return data


def _inspect_user_archive(path,version,arch,cancel=None):
    """Read-only archive inspection: no extraction, links, special entries or execution."""
    required={"bin/intentosd","bin/intentosctl","desktop/settings/intentos-settings.py","scripts/install-user.py","intentos-release.json"}
    seen=set()
    meta=None
    root=f"intentos_{version}_{arch}_user"
    try:
        with gzip.open(path,"rb") as stream, tarfile.open(fileobj=_BoundedArchive(stream,cancel),mode="r|") as tar:
            for entry in tar:
                _cancel(cancel)
                parts=entry.name.rstrip("/").split("/")
                if parts[0]!=root or any(p in ("",".","..") or chr(92) in p for p in parts) or len(parts)>25 or len(entry.name)>300:
                    raise UpdateError("用户包路径不安全")
                name="/".join(parts[1:])
                if not (entry.isdir() or entry.isfile()) or entry.size>128*1024*1024 or entry.mode&0o7000 or name in seen or len(seen)>=15000:
                    raise UpdateError("用户包含重复、异常权限或非普通条目")
                seen.add(name)
                if name=="intentos-release.json":
                    if not entry.isfile() or entry.size>4096:
                        raise UpdateError("用户包版本信息异常")
                    meta=json.loads(tar.extractfile(entry).read())
                if name in required and not entry.isfile():
                    raise UpdateError("缺少必要的普通程序文件")
        if not required.issubset(seen) or not isinstance(meta,dict) or meta.get("channel")!="release" or meta.get("version_base")!=version or meta.get("version")!=version or meta.get("arch")!=arch or not re.fullmatch("[a-f0-9]{40}",meta.get("source_commit","")):
            raise UpdateError("用户包版本、架构或布局无法验证")
    except (OSError,tarfile.TarError,ValueError,TypeError,RecursionError) as exc:
        raise UpdateError("用户包结构无法验证") from exc

def _inspect_deb(path):
    try:
        return [_command(["/usr/bin/dpkg-deb","-f",str(path),field]) for field in ("Package","Version","Architecture")]
    except (OSError,subprocess.SubprocessError):
        raise UpdateError("无法安全读取 DEB 元数据") from None


def download_update(checked,cancel=None,progress=None):
    cache=Path(os.environ.get("XDG_CACHE_HOME",Path.home()/".cache"))/"intentos-update"
    return _download_checked(checked,cancel,progress,installed=installed_state(),fetch=_fetch,cache=cache,inspect=_inspect_deb)


def _require_idle(installed):
    """Never stop the daemon, resume a task, or touch an approval for an upgrade."""
    base = os.environ.get("INTENTOS_BASE_DIR")
    run = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/intentos-run-{os.getuid()}"
    sock = Path(base)/"run/ui.sock" if base else Path(run)/"intentos/ui.sock"
    try:
        sock.stat()
    except FileNotFoundError:
        return
    ctl = (Path(__file__).resolve().parents[2]/"bin/intentosctl"
           if installed["mode"] == "user" else Path("/usr/bin/intentosctl"))
    try:
        status = json.loads(_command([str(ctl), "--json", "status"]))
        tasks = json.loads(_command([str(ctl), "--json", "tasks", "--limit", "100"]))
        if not isinstance(status, dict) or not isinstance(tasks, list):
            raise ValueError
        terminal = {"completed", "partially_completed", "failed", "cancelled"}
        if status.get("pending_approvals") != 0 or any(
                not isinstance(t, dict) or t.get("status") not in terminal for t in tasks):
            raise UpdateError("请先完成运行中的任务和待审批操作，再检查更新。")
    except (OSError, subprocess.SubprocessError, ValueError, TypeError) as exc:
        raise UpdateError("无法确认当前任务状态，已暂停安装。") from exc


def _unpack_user(path, destination, version, arch):
    # Only regular files/directories under a fresh private directory. Never restore
    # archive ownership, special bits or links. Bound decompression on this pass too.
    stem = f"intentos_{version}_{arch}_user"
    _inspect_user_archive(path, version, arch)
    with gzip.open(path, "rb") as raw, tarfile.open(fileobj=_BoundedArchive(raw, None), mode="r|") as tar:
        for entry in tar:
            parts = entry.name.rstrip("/").split("/")
            if parts[0] != stem or any(x in ("", ".", "..") or "\\" in x for x in parts):
                raise UpdateError("用户包路径异常。")
            dest = destination.joinpath(*parts)
            if entry.isdir():
                dest.mkdir(parents=True, exist_ok=True)
            elif entry.isfile() and entry.size <= 128*1024*1024:
                dest.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(entry) as src, dest.open("xb") as out:
                    shutil.copyfileobj(src, out)
                dest.chmod(0o755 if entry.mode & 0o111 else 0o644)
            else:
                raise UpdateError("用户包包含不支持的文件。")
    return destination / stem


def install_update(checked, path):
    installed = installed_state()
    if installed != checked.get("_installed") or installed["mode"] not in ("deb", "user"):
        raise UpdateError("安装方式或版本已变化，请重新检查。")
    if path.is_symlink() or path.name != checked["asset"] or path.stat().st_size > MAX_PACKAGE:
        raise UpdateError("安装文件已变化。")
    with path.open("rb") as src:
        # Ubuntu 22.04 ships Python 3.10, before hashlib.file_digest.
        hasher = hashlib.sha256()
        while chunk := src.read(256 * 1024):
            hasher.update(chunk)
        digest = hasher.hexdigest()
    if digest != checked["_sha256"]:
        raise UpdateError("安装前完整性校验失败。")
    version, arch = checked["version"], installed["arch"]
    if _semver(version) <= _semver(installed["version"]):
        raise UpdateError("当前安装已是相同或更新版本。")
    if installed["mode"] == "deb":
        if tuple(_inspect_deb(path)) != ("intentos", version, arch):
            raise UpdateError("安装包身份已变化。")
        _require_idle(installed)
        try:
            result = subprocess.run(["/usr/bin/pkexec", "/usr/bin/apt-get", "install",
                                     "--no-remove", "-y", str(path.absolute())], stdin=subprocess.DEVNULL)
        except OSError as exc:
            raise UpdateError("无法启动系统授权安装器。") from exc
        if result.returncode or installed_state().get("version") != version:
            raise UpdateError("系统安装未完成，请检查授权或软件包状态。")
    else:
        local = Path(__file__).resolve().parents[2]
        installer = local / "scripts/install-user.py"
        if not installer.is_file() or installer.is_symlink():
            raise UpdateError("当前用户版缺少本机更新组件，请先安装新版。")
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            payload = _unpack_user(path, Path(tmp), version, arch)
            _require_idle(installed)
            # Execute the currently installed helper, never the downloaded script.
            result = subprocess.run(["/usr/bin/python3", "-I", str(installer), "--no-activate",
                                     "--prebuilt", "--update-from", str(payload)], stdin=subprocess.DEVNULL)
            marker = local.parent.parent / "current/intentos-release.json"
            if result.returncode or json.loads(marker.read_text()).get("version") != version:
                raise UpdateError("用户版安装未完成，请检查本地文件和可用空间。")
    return version
