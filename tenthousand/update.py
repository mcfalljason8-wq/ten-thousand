"""Updating from the game's releases on GitHub.

When the game starts it asks GitHub for the latest release. Nothing is downloaded
until the player agrees. The download comes over HTTPS and must match the size and
SHA-256 that GitHub lists for it before it replaces this exe.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from . import VERSION

REPO = "mcfalljason8-wq/ten-thousand"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
FILES = f"https://github.com/{REPO}/releases/download/"
PAGE = f"github.com/{REPO}/releases"
ASSET, HEAD = "TenThousand.exe", b"MZ"   # the file to fetch, and how it must begin
MAX_SIZE = 100_000_000
FROZEN = bool(getattr(sys, "frozen", False))     # running as the exe, not from source


def number(version):
    """'1.2.3' as (1, 2, 3), or None."""
    found = re.fullmatch(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})", version, re.ASCII) if isinstance(version, str) else None
    return tuple(map(int, found.groups())) if found else None


def newer(a, b):
    """Whether release a is newer than copy b. Test copies such as 1.9.0a count as 1.9.0, and are never releases."""
    a, b = number(a), number(b.rstrip("abcdefghijklmnopqrstuvwxyz") if isinstance(b, str) else b)
    return bool(a and b and a > b)


def fetch(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "TenThousand"}), timeout=15)


def read_release(data):
    """(version, url, size, sha256) of a release newer than this copy, or None."""
    try:
        version = data["tag_name"].removeprefix("v")
        asset = next(a for a in data["assets"] if a["name"] == ASSET)
        url, size, digest = asset["browser_download_url"], asset["size"], asset["digest"]
        if (newer(version, VERSION) and url.startswith(FILES) and type(size) is int and 0 < size <= MAX_SIZE
                and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
            return version, url, size, digest[7:]
    except (KeyError, TypeError, AttributeError, StopIteration):
        pass
    return None


class Updater:
    """Looks for and downloads a newer version without holding up the game."""
    def __init__(self):
        self.release = None             # what read_release() found
        self.asked = False              # the player has been told about it
        self.reset()

    def reset(self):
        """Forget any download, including one still running."""
        self.job = None
        self.got = 0
        self.package = None             # the checked new exe
        self.problem = None

    def check(self):
        thread = threading.Thread(target=self._check, daemon=True)
        thread.start()
        return thread

    def _check(self):
        try:
            with fetch(LATEST) as reply:
                self.release = read_release(json.loads(reply.read(2_000_000)))
        except Exception:               # offline, busy or blocked: just play
            pass

    def download(self):
        """Only call this once the player has agreed."""
        self.reset()
        self.job = threading.Thread(target=self._download, daemon=True)
        self.job.start()
        return self.job

    def _download(self):
        me = threading.current_thread()
        _, url, size, digest = self.release
        data, problem = bytearray(), None
        try:
            with fetch(url) as reply:
                while self.job is me and len(data) <= size and (chunk := reply.read(65_536)):
                    data += chunk
                    if self.job is me:
                        self.got = len(data)
            if len(data) != size or data[:2] != HEAD or hashlib.sha256(data).hexdigest() != digest:
                problem = "The download was damaged. Nothing was changed."
        except Exception:
            problem = "The download did not finish. Check the internet connection."
        if self.job is me:              # not cancelled meanwhile
            if problem:
                self.problem = problem
            else:
                self.package = bytes(data)


# ---- replacing the running exe --------------------------------------------------------------
def _beside(exe, kind):
    return exe.with_name(f"{exe.stem}.{kind}{exe.suffix}")


def install(data, exe=None, launch=subprocess.Popen):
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
        return "Could not write to the game's folder. Move the game to another folder and try again."
    try:
        os.replace(new, exe)
        # The reset makes the new exe unpack itself instead of using our files.
        launch([str(exe)], cwd=str(exe.parent), close_fds=True,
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
