#!/usr/bin/env python3
"""Synthetic, model-free test of the native settings socket; never uses live IPC."""
import concurrent.futures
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


def main(binary, repo):
    with tempfile.TemporaryDirectory(prefix="intentos-memory-cas-") as tmp:
        lab = Path(tmp)
        home, base, runtime = [lab / x for x in ("home", "base", "run")]
        for d in (home, base, runtime):
            d.mkdir(mode=0o700)
        env = {"HOME": str(home), "LANG": "C.UTF-8", "PATH": "/usr/bin:/bin",
               "XDG_CONFIG_HOME": str(home/".config"), "XDG_DATA_HOME": str(home/".local/share"),
               "XDG_CACHE_HOME": str(home/".cache"), "XDG_STATE_HOME": str(home/".local/state"),
               "XDG_RUNTIME_DIR": str(runtime)}
        proc = subprocess.Popen([binary, "--no-web", "--base-dir", base, "--repo-root", repo],
                                env=env, cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(200):
                assert proc.poll() is None, "synthetic daemon exited"
                paths = list(base.glob("**/ui.sock"))
                if paths:
                    sock = paths[0]
                    try:
                        with socket.socket(socket.AF_UNIX) as client:
                            client.connect(str(sock))
                        break
                    except OSError:
                        pass
                time.sleep(.05)
            else:
                raise AssertionError("no isolated UI socket")
            def call(method, **params):
                request = dict(id=uuid.uuid4().hex, method=method)
                if params:
                    request["params"] = params
                with socket.socket(socket.AF_UNIX) as c:
                    c.settimeout(8)
                    c.connect(str(sock))
                    c.sendall(json.dumps(request).encode() + b"\n")
                    return json.loads(c.makefile("rb").readline())
            def records():
                r = call("list_memories")
                assert r["ok"]
                return r["result"]
            assert records() == []
            subject = "preference.concurrent"
            def race(expected):
                barrier = threading.Barrier(2)
                def attempt(value):
                    barrier.wait(5)
                    return call("upsert_memory_checked", subject=subject, value=value,
                                expected_memory=expected)
                with concurrent.futures.ThreadPoolExecutor(2) as pool:
                    replies = list(pool.map(attempt, [uuid.uuid4().hex, uuid.uuid4().hex]))
                assert sum(bool(x["ok"]) for x in replies) == 1, replies
                winner = next(x["result"] for x in replies if x["ok"])
                saved, = records()
                assert saved["id"] == winner["id"] and saved["value"] == winner["value"]
                return {k: saved[k] for k in ("id", "value", "updated_at")} | {"kind": "existing"}
            first = race({"kind": "absent"})
            latest = race(first)
            assert latest["id"] == first["id"] and latest["value"] != first["value"]
            assert not call("delete_memory_checked", id=first["id"], expected_memory=first)["ok"]
            assert not call("delete_memory_checked", id=first["id"], expected_memory={"kind":"absent"})["ok"]
            assert call("delete_memory_checked", id=latest["id"], expected_memory=latest)["result"]["deleted"]
            assert not records()
            assert not call("upsert_memory_checked", subject=subject, value="stale resurrection",
                            expected_memory=latest)["ok"]
            assert not records()
            print("PASS real settings socket: single concurrent create/update winner, stale deletion and stale resurrection denied")
        finally:
            proc.terminate()
            proc.wait(timeout=8)


if __name__ == "__main__":
    main(*(Path(x).resolve() for x in sys.argv[1:3]))
