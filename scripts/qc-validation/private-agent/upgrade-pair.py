"""Run only through the isolated upgrade-pair wrapper. No external model or real user configuration."""
from pathlib import Path
from contextlib import contextmanager
import hashlib, json, os, socket, subprocess, time, tomllib, uuid
assert Path.home() == Path("/lab/home") and Path('/old/SOURCE_COMMIT').is_file()
base=Path('/lab/appbase'); root=Path.home()/'.local/share/intentos-install/current'
scoped=Path.home()/'scoped';scoped.mkdir()
def install(src, flag):
    subprocess.run(['bash',f'/{src}/scripts/install-ubuntu.sh',flag,'--no-activate'],check=True)
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
@contextmanager
def serving(src):
    assert json.loads((root/'intentos-release.json').read_text())['source_commit']==Path(f'/{src}/SOURCE_COMMIT').read_text().strip()
    exe=root/'bin/intentosd'
    assert digest(exe)==digest(Path(f'/{src}/bin/intentosd'))
    p=subprocess.Popen([str(exe),'--base-dir',str(base),'--repo-root',str(root),'--no-web'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(120):
            assert p.poll() is None
            try:
                rpc('list_memories');break
            except OSError: time.sleep(.05)
        else:raise AssertionError('missing private socket')
        yield
    finally:p.terminate();p.wait(8)
def rpc(method,**params):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(5);s.connect(str(base/'run/ui.sock'));s.sendall((json.dumps(dict(id=uuid.uuid4().hex,method=method,**({'params':params} if params else {})))+'\n').encode())
        r=json.loads(s.makefile('rb').readline());assert r['ok'],(method,r.get('error'))
        return r['result']
def scope():
    return tomllib.loads((base/'config/config.toml').read_text())['authorized_directories']
install('old','--prebuilt')
with serving('old'):
    row=rpc('upsert_memory',subject='preference.fixture',value='keep-local')
    rpc('update_authorized_directories',directories=[str(scoped)])
    assert scope()==[str(scoped)]
install('new','--prebuilt')
with serving('new'):
    rows=rpc('list_memories')
    assert any(x['id']==row['id'] and x['value']=='keep-local' for x in rows)
    assert scope()==[str(scoped)]
install('new','--rollback')
with serving('old'):
    assert any(x['id']==row['id'] and x['value']=='keep-local' for x in rpc('list_memories'))
    assert scope()==[str(scoped)]
print('PASS previous installed program -> new exact program -> rolled back program: confirmed original memory ID/value and granted scope retained; each previous daemon exited first.')
