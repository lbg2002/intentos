"""Single-instance requests: only display intents and opaque one-use handles on D-Bus."""
import argparse
import os
import re
import secrets
import stat
import time
from pathlib import Path

LAYOUTS = ("classic", "launcher", "immersive", "capsule")
MAX_BYTES = 32768


def parse(args, public=False):
    p = argparse.ArgumentParser(prog="intentos-launcher", allow_abbrev=False)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--show", action="store_true")
    mode.add_argument("--toggle", action="store_true")
    p.add_argument("--layout", choices=(*LAYOUTS, "default"))
    p.add_argument("--clipboard-ask", action="store_true")
    if public:
        p.add_argument("--draft", type=valid_token)
    else:
        p.add_argument("text", nargs="*")
    return p.parse_args(args)


def valid_token(value):
    if not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("invalid draft")
    return value


def _dirfd():
    # Never fall back to shared /tmp. Require the session's private runtime root.
    root = os.environ.get("XDG_RUNTIME_DIR")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    if not root or not os.path.isabs(root):
        raise ValueError("no private runtime directory")
    parent = os.open(root, flags)
    try:
        info = os.fstat(parent)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("runtime directory not private")
        try:
            os.mkdir("intentos-launcher-drafts", 0o700, dir_fd=parent)
        except FileExistsError:
            pass
        fd = os.open("intentos-launcher-drafts", flags, dir_fd=parent)
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            os.close(fd)
            raise ValueError("draft directory not private")
        return fd
    finally:
        os.close(parent)


def stage(text):
    data = text.encode()
    if len(data) > MAX_BYTES:
        raise ValueError("draft exceeds 32 KiB")
    token = secrets.token_hex(16)
    d = _dirfd()
    try:
        fd = os.open(token, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=d)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    finally:
        os.close(d)
    return token


def consume(token):
    token = valid_token(token)
    d = _dirfd()
    try:
        fd = os.open(token, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=d)
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
                raise ValueError("unsafe draft")
            os.unlink(token, dir_fd=d)
            if info.st_size > MAX_BYTES or not -2 < time.time() - info.st_mtime < 60:
                raise ValueError("expired or oversized draft")
            return f.read(MAX_BYTES + 1).decode()
    finally:
        os.close(d)
