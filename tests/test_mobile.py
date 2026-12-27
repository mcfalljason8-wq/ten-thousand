"""The phone version: its own screens by touch, and phones against PCs."""
import random
import subprocess
import sys
from pathlib import Path

import pytest

from tests import test_net as N
from tests.test_net import HERE, tick, until, world  # noqa: F401
from tenthousand import app as A
from tenthousand import mobile as M
from tenthousand import net, update
from tenthousand.rules import Rules
from tools.phone import Platform

ROOT = Path(__file__).parent.parent


class Touch:
    """A phone and a finger."""
    def __init__(self, size=(1080, 2340)):
        self.platform = Platform()
        self.size = size
        self.phone = M.Phone(self.platform, (*size, 60, 40))

    def go(self, n=1, events="", dt=.05):
        for i in range(n):
            self.out = self.phone.tick(dt, *self.size, 60, 40, events if i == 0 else "")
        return self.out

    def labels(self):
        """Every text on screen with where it is."""
        found = {}
        for line in self.out.split("\n"):
            kind, *a = line.split("\t")
            if kind == "T":
                found[a[6]] = float(a[0]), float(a[1])
        return found

    def tap(self, label):
        self.go()
        x, y = self.labels()[label]
        self.go(1, f"down {x} {y}")
        self.go(1, f"tap {x} {y}")


@pytest.fixture
def touch(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    A.pygame.display.init()
    A.pygame.font.init()
    random.seed(3)
    return Touch()


@pytest.mark.parametrize("size,seats,house", [((1080, 2340), 2, False), ((720, 1280), 6, True), ((1600, 2000), 3, True)])
def test_whole_game_by_touch(touch, size, seats, house):
    touch.size = size
    phone = touch.phone
    phone.settings.players = [A.seat(f"P{i}", i > 1) for i in range(seats)]
    phone.settings.rules = Rules(house=house)
    touch.tap("Start game")
    table = phone.scene
    table.game.rng = random.Random(seats)
    for _ in range(60_000):
        if table.mode == "over":
            break
        if table.mode == "off_wait":
            touch.tap("Roll for first")
        elif table.human and table.mode == "ready":
            touch.tap("Roll 6")
        elif table.human and table.mode == "choose":
            touch.tap("Best pick")
            touch.go()
            banks = [t for t in touch.labels() if t.startswith("Bank ")]
            touch.tap(banks[0] if banks else next(t for t in touch.labels() if t.startswith("Roll ") and t[5:].isdigit()))
        else:
            touch.go()
    assert table.mode == "over" and table.game.leader_total >= 10_000
    touch.go(5)
    touch.tap("Play again")
    assert isinstance(phone.scene, M.Table) and phone.scene is not table


def test_tapping_dice_and_seeing_the_pad(touch):
    phone = touch.phone
    phone.settings.players = [A.seat("Ann"), A.seat("Bo")]
    phone.go_table()
    t = phone.scene
    t.game.set_first(0)
    t.start_turn()
    dice = iter([3, 3, 3, 1, 2, 6])
    t.game.rng = type("R", (), {"randint": lambda *_: next(dice)})()
    touch.tap("Roll 6")
    while t.mode != "choose":
        touch.go()
    x, y = phone.ui.pt(*t.dice[0].pos)
    touch.go(1, f"down {x} {y}")
    assert not t.selected, "a tap counts when the finger lifts"
    touch.go(1, f"tap {x} {y}")
    assert t.selected == {0, 1, 2}
    touch.tap("Bank 300")
    while t.seat != 1:
        touch.go()
    touch.tap("Ann")
    assert phone.overlay == "pad"
    touch.go()
    assert "first to 10,000" in touch.labels()
    touch.go(1, "back")
    assert phone.overlay is None and phone.scene is t
    touch.go(1, "back")
    assert phone.overlay == "menu"
    touch.tap("Scoring")
    touch.tap("Back")
    touch.go(1, "back")
    touch.tap("End game, change setup")
    assert isinstance(phone.scene, M.Setup)


def test_setup_by_touch(touch):
    phone, platform = touch.phone, touch.platform
    touch.tap("Player 1")
    assert platform.asked == ("Name", "Player 1", 12)
    touch.go(1, "text Bob\u200b\t the very long name")
    assert phone.settings.players[0][0] == "Bob the very"
    touch.tap("Add player")
    assert len(phone.settings.players) == 3
    touch.tap("House rules")
    touch.go()
    x, y = touch.labels()["Use house rules"]
    x = phone.ui.pt(618, 0)[0]
    touch.go(1, f"tap {x} {y}")
    assert phone.settings.rules.house
    phone.scene.edit(0)
    touch.go()
    x, y = touch.labels()["Hue"]
    x = phone.ui.pt(240 + 410 * 2 / 3, 0)[0]
    touch.tap("Classic ivory")
    phone.scene.hsv = [0, 1, 1]
    touch.go(1, f"down {phone.ui.pt(300, 0)[0]} {y}")
    touch.go(1, f"move {x} {y + 300}")             # sliding off the bar still counts
    touch.go(1, "up")
    assert phone.settings.players[0][2] == (0, 0, 255)
    touch.go(1, "back")
    assert phone.overlay is None
    assert A.Settings().players[0][2] == (0, 0, 255)
    touch.go(1, "back")
    assert "leave" in platform.log


def test_every_screen_stays_on_the_page(touch):
    phone = touch.phone
    phone.settings.set_rule(house=True)
    phone.settings.players = [A.seat("WWWWWWWWWWWW") for _ in range(6)]
    for kind in A.KINDS:
        phone.records.offer(kind, 88_888, "WWWWWWWWWWWW", "Two three of a kinds + Two three of a kinds, house rules")
    phone.updater.release, phone.updater.asked = ("10.10.10", "", 22_000_000, ""), True

    def check():
        touch.go()
        for line in touch.out.split("\n"):
            kind, *a = line.split("\t")
            if kind != "T":
                continue
            x, y, size, anchor = float(a[0]), float(a[1]), float(a[3]), int(a[5])
            w = touch.platform.width(a[6], a[2]) * size / 100
            left = x - w * anchor / 2
            assert left > -1 and left + w < touch.size[0] + 1 and 60 <= y <= touch.size[1] - 40, a[6]
    for touch.size in ((1080, 2340), (720, 1280), (1080, 1920), (1600, 2000)):
        phone.go_setup()
        for tab in ("players", "rules"):
            phone.scene.tab = tab
            check()
        phone.scene.edit(0)
        check()
        phone.overlay = "update"
        check()
        phone.go_table()
        phone.scene.game.set_first(0)
        phone.scene.start_turn()
        for p in phone.scene.game.players:
            p.total, p.history, p.lost = 9950, [500, None, 9950] * 12, {1: 12_000}
        for phone.overlay in (None, "pad", "menu", "records", "scoring"):
            check()
        phone.overlay = None
        phone.scene.finish()
        touch.go(3)
        phone.scene = M.FreeRoll(phone)
        phone.scene.top = [(88_888, 100)] * 11
        for phone.overlay in (None, "pad"):
            check()
        phone.overlay = None
        phone.go_lobby(net.Host(phone.settings.players, phone.settings.rules, HERE, 0))
        check()
        phone.scene.close()


@pytest.mark.parametrize("phone_hosts", [True, False])
def test_phone_and_pc_play_together(world, monkeypatch, phone_hosts):
    pc, touch = world(), Touch()
    host, guest = (touch.phone, pc) if phone_hosts else (pc, touch.phone)
    wire = net.Host([A.seat("Ann")], Rules(house=True), HERE, 0)
    host.go_lobby(wire)
    guest.go_setup()
    guest.scene = (A.Lobby if phone_hosts else M.NetLobby)(guest)
    guest.settings.players[0][0] = "Bo"
    guest.scene.join(f"{HERE}:{wire.port}")
    until(lambda: len(wire.players) == 2 and guest.scene.wire.players, host, guest)
    N.begin(host, [guest])
    tables = [host.scene, guest.scene]
    assert isinstance(tables[0 if phone_hosts else 1], M.Table)

    def play():
        for t in tables:
            N.act(t)
        return all(t.mode == "over" for t in tables)
    until(play, host, guest, seconds=60)
    assert N.state(tables[0]) == N.state(tables[1])
    touch.phone.scene.close()


def test_update_goes_to_android(touch, monkeypatch):
    phone = touch.phone
    phone.updater.release = "9.0.0", "", 5, ""
    monkeypatch.setattr(phone.updater, "download", lambda: setattr(phone.updater, "package", b"PK..."))
    touch.go(2)
    assert phone.overlay == "update" and phone.updater.package is None
    touch.tap("Update now")
    touch.go(2)
    assert ("install", b"PK...") in touch.platform.log and phone.overlay is None
    touch.go(1, "failed The update was not installed. Nothing was changed.")
    touch.go()
    assert "The update was not installed." in touch.labels()


def test_runs_without_pygame(tmp_path):
    """As on the phone, where a small stand-in takes pygame's place."""
    code = """
import random, sys
import pygame
assert "android" in pygame.__file__
from tenthousand import mobile, update
class P:
    def nearby(self): return "192.168.1.20 192.168.1.255\\n"
    def __getattr__(self, name): return lambda *a: 50.0
import os
phone = mobile.start(P(), sys.argv[1], False)
assert update.ASSET == "TenThousand.apk"
from tenthousand import net
assert net.my_address() == "192.168.1.20"
go = lambda ev="": phone.tick(.05, 1080, 2340, 0, 0, ev)
go(); phone.settings.set_rule(house=True)
for kind in (mobile.Table, mobile.FreeRoll):
    t = phone.scene = kind(phone)
    for _ in range(3000):
        go()
        if t.mode == "off_wait": t.do("rolloff")
        elif t.human and t.mode == "ready": t.do("roll")
        elif t.human and t.mode == "choose": t.pick_best(); go(); t.do("keep", t.selected)
for phone.overlay in ("menu", "scoring", "records", "pad"): go()
lobby = phone.scene = mobile.NetLobby(phone); phone.overlay = None; go(); lobby.host(); go(); lobby.close()
"""
    env = {**__import__("os").environ, "PYTHONPATH": f"{ROOT / 'android/app/src/main/python'}{__import__('os').pathsep}{ROOT}"}
    done = subprocess.run([sys.executable, "-c", code, str(tmp_path)], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
