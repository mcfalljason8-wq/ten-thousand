"""Updating from another player's PC.

An update is a program that will be run, so it is only accepted if it carries a
signature made with the author's private key (see tools/sign.py). The signature
covers the version too, so an old build cannot be passed off as a new one.

A signed exe ends with: signature (64 bytes), version (16), MAGIC (16).
"""
import hashlib
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import VERSION

PUBLIC_KEY = bytes.fromhex("61fc46a14d858ff762f03711740faaab667b20e9882a0f837a90c3e8ef4cdff7")
MAGIC = b"TENTHOUSAND-SIG1"
TRAILER = 96
MAX_SIZE = 100_000_000
FROZEN = bool(getattr(sys, "frozen", False))     # running as the exe, not from source


def number(version):
    """'1.2.3' as (1, 2, 3), or None."""
    found = re.fullmatch(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})", version, re.ASCII) if isinstance(version, str) else None
    return tuple(map(int, found.groups())) if found else None


def newer(a, b):
    a, b = number(a), number(b)
    return bool(a and b and a > b)


# ---- Ed25519 signature check (RFC 8032) ----------------------------------------------
# Written out here because a full cryptography library would add several MB to the exe.
# Checking a public signature involves no secrets, so timing does not matter.
_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_DD = -121665 * pow(121666, -1, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _add(p, q):
    a, b = (p[1] - p[0]) * (q[1] - q[0]) % _P, (p[1] + p[0]) * (q[1] + q[0]) % _P
    c, d = 2 * p[3] * q[3] * _DD % _P, 2 * p[2] * q[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % _P, g * h % _P, f * g % _P, e * h % _P


def _times(k, p):
    out = (0, 1, 1, 0)
    while k:
        if k & 1:
            out = _add(out, p)
        p = _add(p, p)
        k >>= 1
    return out


def _point(data):
    y = int.from_bytes(data, "little")
    sign, y = y >> 255, y & (1 << 255) - 1
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_DD * y * y + 1, -1, _P) % _P
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * _I % _P
    if (x * x - x2) % _P or not x and sign:
        return None
    if x & 1 != sign:
        x = _P - x
    return x, y, 1, x * y % _P


_BASE = _point((4 * pow(5, -1, _P) % _P).to_bytes(32, "little"))


def signed_by(key, message, signature):
    a, r = _point(key), _point(signature[:32])
    s = int.from_bytes(signature[32:], "little")
    if len(signature) != 64 or a is None or r is None or s >= _L:
        return False
    k = int.from_bytes(hashlib.sha512(signature[:32] + key + message).digest(), "little") % _L
    p, q = _times(s, _BASE), _add(r, _times(k, a))
    return (p[0] * q[2] - q[0] * p[2]) % _P == 0 and (p[1] * q[2] - q[1] * p[2]) % _P == 0


# ---- signed exe files -------------------------------------------------------------------
def statement(version, body):
    """What gets signed."""
    return b"tenthousand update\0" + version.encode() + b"\0" + hashlib.sha256(body).digest()


def check(data, key=None):
    """The version of a genuine signed exe, or None."""
    if len(data) <= TRAILER or data[:2] != b"MZ" or data[-16:] != MAGIC:
        return None
    body, signature, tag = data[:-TRAILER], data[-96:-32], data[-32:-16]
    try:
        version = tag.rstrip(b"\0").decode("ascii")
    except UnicodeDecodeError:
        return None
    if number(version) and signed_by(key or PUBLIC_KEY, statement(version, body), signature):
        return version
    return None


def own_package():
    """This very exe, if it is one that others can accept."""
    if not FROZEN:
        return None
    try:
        data = Path(sys.executable).read_bytes()
    except OSError:
        return None
    return data if check(data) == VERSION else None


# ---- replacing the running exe --------------------------------------------------------------
def _beside(exe, kind):
    return exe.with_name(f"{exe.stem}.{kind}{exe.suffix}")


def install(data, address, exe=None, launch=subprocess.Popen):
    """Swap in the new exe and start it. Returns an error text, or None when done.
    Windows lets a running exe be renamed but not overwritten."""
    exe = Path(exe or sys.executable)
    new, old = _beside(exe, "new"), _beside(exe, "old")
    try:
        new.write_bytes(data)
        old.unlink(missing_ok=True)
        os.replace(exe, old)
    except OSError:
        try:
            new.unlink(missing_ok=True)
        except OSError:
            pass
        return f"Could not write to {exe.parent}. Move the game to another folder and try again."
    try:
        os.replace(new, exe)
        # The reset makes the new exe unpack itself instead of using our files.
        launch([str(exe), "--join", address], cwd=str(exe.parent), close_fds=True,
               env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    except OSError:
        os.replace(old, exe)            # put the working copy back
        return "The new version could not be started, so nothing was changed."
    return None


def clean_up(exe=None, tries=40):
    """Remove the previous exe left by install(), once it has finished closing."""
    if not (exe or FROZEN):
        return None
    old = _beside(Path(exe or sys.executable), "old")

    def work():
        for _ in range(tries):
            try:
                old.unlink(missing_ok=True)
                return
            except OSError:
                time.sleep(.5)
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread
