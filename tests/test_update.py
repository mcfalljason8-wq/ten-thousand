"""Updating, against a small web server on this PC that stands in for GitHub."""
import hashlib
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
import pygame
import pytest

from tenthousand import app as A
from tenthousand import update
from tests.test_app import app, step  # noqa: F401

EXE = b"MZ" + bytes(range(256)) * 2000
NOW, NOT_NOW = (540, 544), (774, 544)


@pytest.fixture
def github(monkeypatch):
    """Paths and what is served there; a None body hangs until the test ends."""
    done, pages = threading.Event(), {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = pages.get(self.path)
            if self.path not in pages:
                self.send_error(404)
                return
            self.send_response(200)
            self.end_headers()
            if body is None:
                done.wait(10)
            else:
                self.wfile.write(body)

        def log_message(self, *a):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/"
    monkeypatch.setattr(update, "LATEST", base + "latest")
    monkeypatch.setattr(update, "FILES", base + "files/")
    pages["/latest"] = json.dumps(release(base + "files/x.exe")).encode()
    pages["/files/x.exe"] = EXE
    yield pages
    done.set()
    server.shutdown()
    server.server_close()


def release(url=update.FILES + "v9.0.0/TenThousand.exe", tag="v9.0.0", **asset):
    return {"tag_name": tag, "assets": [{"name": "notes.txt"}, {
        "name": "TenThousand.exe", "browser_download_url": url, "size": len(EXE),
        "digest": "sha256:" + hashlib.sha256(EXE).hexdigest(), **asset}]}


def until(app, check):
    end = time.monotonic() + 8
    while not check():
        assert time.monotonic() < end, "timed out"
        step(app)
        time.sleep(.002)


@pytest.fixture
def installed(monkeypatch):
    got = []
    monkeypatch.setattr(update, "install", lambda data: got.append(data))
    return got


def test_asks_first_then_updates(app, github, installed):
    app.updater.check().join(8)
    step(app)
    assert app.overlay == "update"
    for _ in range(10):
        step(app, keys=[pygame.K_RETURN, pygame.K_SPACE])
    assert app.updater.job is None and not installed        # nothing without a click
    step(app, click=NOW)
    until(app, lambda: not app.running)
    assert installed == [EXE]


def test_not_now_asks_no_more_but_leaves_a_button(app, github, installed):
    app.go_home()
    app.updater.check().join(8)
    step(app)
    step(app, click=NOT_NOW)
    step(app, 5)
    assert app.overlay is None and app.updater.job is None
    step(app, click=(500, 750))
    assert app.overlay == "update"
    step(app, keys=[pygame.K_ESCAPE])
    assert app.overlay is None and app.running and not installed


def test_never_interrupts_a_game(app, github):
    step(app, keys=[pygame.K_RETURN])
    app.updater.check().join(8)
    step(app, 10)
    assert isinstance(app.scene, A.Table) and app.overlay is None
    app.go_setup()
    step(app)
    assert app.overlay == "update"


@pytest.mark.parametrize("body", [EXE[:-1], EXE + b"x", b"MZ!" + EXE[3:], b""])
def test_damaged_download_is_not_installed(app, github, installed, body):
    app.updater.check().join(8)
    step(app)
    github["/files/x.exe"] = body
    step(app, click=NOW)
    until(app, lambda: app.updater.problem)
    step(app, 3)
    assert "damaged" in app.updater.problem and app.running and not installed
    github["/files/x.exe"] = EXE                            # and Try again works
    step(app, click=NOW)
    until(app, lambda: installed)


def test_cancel_and_failed_install(app, github, monkeypatch):
    app.go_home()
    app.updater.check().join(8)
    step(app)
    github["/files/x.exe"] = None
    step(app, click=NOW)
    step(app, 3)
    step(app, click=NOT_NOW)
    assert app.overlay is None and app.updater.job is None
    github["/files/x.exe"] = EXE
    monkeypatch.setattr(update, "install", lambda data: "Could not write.")
    step(app, click=(500, 750))
    step(app, click=NOW)
    until(app, lambda: app.updater.problem)
    step(app, 3)
    assert app.running and app.overlay == "update"


@pytest.mark.parametrize("page", [b"", b"<html>", b"[]", b"null", b'{"tag_name": null, "assets": 5}', None])
def test_no_answer_from_github_is_harmless(app, github, page):
    if page is None:
        del github["/latest"]
    else:
        github["/latest"] = page
    app.updater.check().join(8)
    step(app, 3)
    assert app.updater.release is None and app.overlay is None


def test_what_counts_as_an_update():
    assert update.read_release(release())[0] == "9.0.0"
    for bad in (release(tag="v" + update.VERSION), release(tag="v99.0.0a"), release(tag="v0.1.0"), release(tag="nightly"),
                release("https://example.com/TenThousand.exe"), release(digest=None), release(digest="md5:1"),
                release(size=0), release(size=10 ** 12), release(size="5"), release(name="Other.exe")):
        assert update.read_release(bad) is None


def test_install_swaps_and_rolls_back(tmp_path):
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"old")
    started = []
    assert update.install(b"new", exe, lambda args, **k: started.append((args, k["env"]))) is None
    assert exe.read_bytes() == b"new" and started[0][0] == [str(exe)]
    assert started[0][1]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    update.clean_up(exe).join(5)
    assert [p.name for p in tmp_path.iterdir()] == ["Game.exe"]

    def broken(*a, **k):
        raise OSError
    assert "nothing was changed" in update.install(b"newer", exe, broken)
    assert exe.read_bytes() == b"new"
    assert "Could not write" in update.install(b"x", tmp_path / "gone" / "Game.exe")


def test_version_order():
    assert update.newer("1.10.0", "1.9.9") and not update.newer("1.3.0", "1.3.0")
    for junk in (None, 5, "", "1.2", "1.2.3.4", "a.b.c", "1.2.3\n", "٣.1.1"):
        assert not update.newer(junk, "0.0.1") and not update.newer("9.9.9", junk)


def test_copies_for_trying_things_out():
    """1.9.0a comes after 1.9.0 and before whatever is released next."""
    assert update.newer("1.9.1", "1.9.0a") and update.newer("1.10.0", "1.9.0f")
    assert not update.newer("1.9.0", "1.9.0a") and not update.newer("1.9.1a", "1.9.0") and not update.newer("1.9.1", None)
