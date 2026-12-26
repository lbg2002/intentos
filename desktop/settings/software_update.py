"""Manual stable-release lookup and verified Debian update. No startup polling."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

APP = 'IntentOS'
PACKAGE = 'intentos'
REPO = 'lbg2002/intentos'
API = 'https://api.github.com/repos/' + REPO + '/releases/latest'


class UpdateError(Exception):
    pass


def command(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=20).strip()


def installed():
    fields = command('/usr/bin/dpkg-query', '-W', '-f=${db:Status-Status} ${Version} ${Architecture}', PACKAGE).split()
    if len(fields) != 3 or fields[0] != 'installed':
        raise UpdateError('请先使用正式 DEB 安装此应用。')
    return fields[1], fields[2]


def target(version, arch):
    if arch != 'amd64':
        raise UpdateError('当前架构没有适用的安装包。')
    return version


def latest():
    req = Request(API, headers={'Accept': 'application/vnd.github+json', 'User-Agent': PACKAGE + '-update'})
    try:
        with urlopen(req, timeout=12) as response:
            if response.geturl() != API:
                raise UpdateError('更新来源已变化。')
            raw = response.read(524289)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise
    if len(raw) > 524288:
        raise UpdateError('版本信息过大。')
    return json.loads(raw)


def offer(data, current, arch):
    if data is None:
        return None
    tag = data.get('tag_name', '')
    match = re.fullmatch(r'v?(\d{1,5}\.\d{1,5}\.\d{1,5}(?:\+guard\.\d{1,6})?)', tag, re.ASCII)
    if not match or data.get('draft') is not False or data.get('prerelease') is not False:
        raise UpdateError('未找到可靠的正式版本。')
    version = target(match.group(1), arch)
    if subprocess.run(['/usr/bin/dpkg', '--compare-versions', version, 'gt', current], timeout=5).returncode:
        return None
    filename = f'{PACKAGE}_{version}_{arch}.deb'
    asset = next((a for a in data['assets'] if a['name'] == filename), {})
    url = asset.get('browser_download_url', '')
    root = f'https://github.com/{REPO}/releases/download/'
    expected = {root + t + '/' + f for t in (tag, quote(tag)) for f in (filename, quote(filename))}
    size = asset.get('size')
    digest = asset.get('digest') or ''
    if (url not in expected or asset.get('state') != 'uploaded' or type(size) is not int
            or not 0 < size <= 1024**3 or not re.fullmatch('sha256:[a-f0-9]{64}', digest)):
        raise UpdateError('适配此系统的安装包或校验信息尚未发布。')
    notes = str(data.get('body') or '').strip()
    notes = re.sub(r'!?\[([^]]*)\]\([^)]*\)', r'\1', notes)
    notes = re.sub(r'(?m)^#{1,6}\s*', '', notes).replace('**', '').replace(chr(96), '')
    notes = re.sub(r'(?m)^[-*] ', '•  ', notes)[:10000] or '本次更新没有附加说明。'
    token = hashlib.sha256(json.dumps([data['id'], tag, url, size, digest, data.get('body'),
                                       current, arch]).encode()).hexdigest()
    return dict(tag=tag, version=version, arch=arch, size=size, sha=digest[7:], url=url,
                notes=notes, token=token)


def check():
    current, arch = installed()
    return dict(current=current, offer=offer(latest(), current, arch))


def download(item, path):
    got = 0
    started = time.monotonic()
    digest = hashlib.sha256()
    with urlopen(item['url'], timeout=30) as src, path.open('xb') as out:
        final = urlparse(src.geturl())
        if final.scheme != 'https' or final.hostname not in (
                'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'):
            raise UpdateError('下载地址异常，安装已停止。')
        while block := src.read(262144):
            got += len(block)
            if got > item['size'] or time.monotonic() - started > 900:
                raise UpdateError('下载超时或安装包大小异常。')
            digest.update(block)
            out.write(block)
    if got != item['size'] or digest.hexdigest() != item['sha']:
        raise UpdateError('安装包校验失败。')
    for field, value in [('Package', PACKAGE), ('Version', item['version']), ('Architecture', item['arch'])]:
        if command('/usr/bin/dpkg-deb', '-f', str(path), field) != value:
            raise UpdateError('安装包名称、版本或架构不匹配。')


def install(token):
    runtime = Path('/run/user') / str(os.getuid())
    with (runtime / (PACKAGE + '-update.lock')).open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise UpdateError('另一个更新正在进行。')
        item = check()['offer']
        if not item or item['token'] != token:
            raise UpdateError('版本信息已变化，请重新检查。')
        with tempfile.TemporaryDirectory(prefix=PACKAGE+'-update-') as folder:
            path = Path(folder) / (PACKAGE+'.deb')
            download(item, path)
            fresh = check()['offer']
            if not fresh or fresh['token'] != token:
                raise UpdateError('版本信息已变化，请重新检查。')
            result = subprocess.run(['/usr/bin/pkexec', '/usr/bin/apt-get', 'install',
                                     '--no-remove', '-y', str(path)], check=False)
            if result.returncode or installed() != (item['version'], item['arch']):
                raise UpdateError('安装未完成，请检查系统授权和软件包状态。')
    return '已安装 ' + item['tag'] + '，请重新打开应用。'


def main():
    applying = len(sys.argv) == 3 and sys.argv[1] == '--install'
    try:
        if applying:
            result = install(sys.argv[2])
        else:
            print(json.dumps(check(), ensure_ascii=True))
            return 0
        code = 0
    except Exception as exc:
        result = str(exc) if isinstance(exc, UpdateError) else '请检查网络连接和 DEB 安装状态后重试。'
        if not applying:
            print(json.dumps({'error': result}))
            return 1
        code = 1
    subprocess.run(['/usr/bin/notify-send', '--app-name='+APP, '软件更新', result], check=False)
    return code


if __name__ == '__main__':
    sys.exit(main())
