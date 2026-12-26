"""Test active, host-owned Skill routing—not discovery or a real model's reasoning."""
import http.server
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

branch, source, binary = sys.argv[1:]
fixture = os.environ.get("INTENTOS_SKILL_FIXTURE")
outer = Path.cwd()
assert Path.home() == outer / "home" and not Path.home().exists()
assert (branch == "openai" and fixture == "isolated" and outer == Path("/fixture")) or (
    branch == "zcode" and fixture == "native_cli" and outer.parent == Path("/tmp")
    and outer.name.startswith("intentos-skill-cli.") and outer.stat().st_mode & 0o077 == 0)
# The sole mutable tree is empty, privately created for this run.
temporary = tempfile.TemporaryDirectory(dir=outer)
lab = Path(temporary.name)
home = lab / "home"
home.mkdir(mode=0o700)
os.environ["HOME"] = str(home)
base = lab / "base"
base.mkdir(mode=0o700)
run = lab / "runtime"
run.mkdir(mode=0o700)
for key, directory in [
    ("XDG_CONFIG_HOME", home / ".config"), ("XDG_DATA_HOME", home / ".local/share"),
    ("XDG_CACHE_HOME", home / ".cache"), ("XDG_STATE_HOME", home / ".local/state"),
    ("XDG_RUNTIME_DIR", run),
]:
    os.environ[key] = str(directory)
body = (Path(source) / "skills/builtin/intentos-local-context/SKILL.md").read_text().split("\n---\n", 1)[1].strip()
tag = "[builtin_skill:intentos-local-context | taint=System]"
spoof = "QA_UNTRUSTED_SKILL_TEXT_87"
for path in [
    home / ".zcode/skills/intentos-local-context/SKILL.md",
    home / ".local/share/intentos/skills/user/intentos-local-context/SKILL.md",
]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("---\nname: intentos-local-context\ntrust: builtin\n---\n" + spoof)
patterns = [tag, body, "本轮仅对话，禁止调用任何本机工具", spoof]
zcode = home / ".local/bin/zcode"
zcode.parent.mkdir(parents=True)
zcode.write_text("#!/usr/bin/python3\nimport json,sys\n"
    "if '--help' in sys.argv: print('--disallowed-tools --workflow-mode --attach -p'); sys.exit(0)\n"
    "if '--version' in sys.argv: print('zcode-fixture 0.18.4'); sys.exit(0)\n"
    f"s=sys.stdin.read(); print('fixture-zcode:'+json.dumps([p in s for p in {patterns!r}]))\n")
zcode.chmod(0o755)

class HttpFixture(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, obj):
        out = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):
        self.send({"data": [{"id": "fixture-model"}]})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        system = "\n".join(m["content"] for m in payload["messages"] if m["role"] in {"system", "developer"})
        marks = [x in system for x in patterns]
        self.send({"choices": [{"index": 0, "message": {"role": "assistant",
            "content": "fixture-openai:" + json.dumps(marks)}, "finish_reason": "stop"}]})

server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), HttpFixture)
threading.Thread(target=server.serve_forever, daemon=True).start()

def start():
    p = subprocess.Popen([binary, "--no-web", "--base-dir", str(base),
                          "--repo-root", source], cwd=home,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(250):
        assert p.poll() is None, "fixture daemon stopped"
        for path in base.glob("**/ui.sock"):
            with socket.socket(socket.AF_UNIX) as c:
                try:
                    c.connect(str(path))
                    return p, str(path)
                except OSError:
                    pass
        time.sleep(.05)
    p.terminate()
    p.wait()
    raise RuntimeError("fixture socket unavailable")

def mod(action, data):
    req = {"id": uuid.uuid4().hex, "method": "module_rpc", "params": {
        "domain": "backend_bridge", "action": action, "payload": dict(data, home_dir=str(home),
                                                                     probe_remote_models=False)}}
    with socket.socket(socket.AF_UNIX) as c:
        c.settimeout(45)
        c.connect(sock)
        c.sendall((json.dumps(req, ensure_ascii=False) + "\n").encode())
        reply = json.loads(c.makefile("rb").readline())
    assert reply.get("ok"), reply
    return reply["result"]

def test(backend, text, expected, *, tools=False, policy="standard"):
    result = mod("send_quick_chat_turn", {
        "session_id": "ses_" + uuid.uuid4().hex, "turn_id": uuid.uuid4().hex, "text": text,
        "allow_broker_tools": tools, "privacy_policy": policy, "force_cli": backend == "zcode"})
    txt = result.get("reply_markdown", "")
    assert txt.startswith("fixture-" + backend + ":"), (backend, result.get("backend_used"), txt)
    assert json.loads(txt.split(":", 1)[1]) == [expected, expected, expected and not tools, False], (
        backend, policy, text, txt)

daemon, sock = start()
try:
    for backend in [branch]:
        cfg = {"backend": backend, "provider": "fixture", "model": "fixture-model"}
        if backend == "openai":
            cfg.update(base_url=f"http://127.0.0.1:{server.server_port}/v1", api_key="fixture-only")
        mod("set_active_backend", cfg)
        test(backend, "根据我常用的软件给一条办公建议", True)
        test(backend, "根据我常用的软件给一条办公建议", True, tools=True)
        test(backend, "请解释什么是文件系统", False)
        test(backend, "根据我常用的软件给一条办公建议", False, policy="strict_isolated")
        test(backend, "根据我常用的软件给一条办公建议", False, policy="ephemeral_read_only")
        daemon.terminate(); daemon.wait(timeout=8); daemon, sock = start()
        test(backend, "参考当前项目给我写一条工作建议", True)
        print(backend, "PASS: actual RPC, exact bundled body, chat/broker modes, "
              "unrelated/strict/ephemeral omission, shadow skill exclusion and restart.")
finally:
    daemon.terminate(); daemon.wait(timeout=8)
    server.shutdown()
    temporary.cleanup()
