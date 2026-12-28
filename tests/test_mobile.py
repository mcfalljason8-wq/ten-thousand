"""The phone version: its own screens by touch, and phones against PCs."""
import random
import subprocess
import sys
from pathlib import Path

import pytest

from tests import test_net as N
from tests.test_net import place, tick, until, world  # noqa: F401
from tenthousand import app as A
from tenthousand import mobile as M
from tenthousand import net, update
from tenthousand.rules import Rules
from tools.phone import Platform

ROOT = Path(__file__).parent.parent


class Touch:
    """A phone and a finger."""
    def __init__(self, size=(1080, 2340)):
        A.pygame.display.init()
        A.pygame.font.init()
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
        wire = phone.line = Wire()
        lobby = phone.scene = M.OnlineLobby(phone)
        phone.settings.server, phone.settings.user = "a-very-long-name.for-a-server.example.com", "WWWWWWWWWWWW"
        long = "Could not reach the server. Check the address and your internet connection."
        for wire.on, wire.been_on, wire.room in ((False, False, None), (True, True, None), (True, True, 1), (False, True, 1)):
            for wire.you, lobby.view in ((0, ""), (1, ""), (0, "people"), (0, "account")):
                wire.tell(long)
                check()
        wire.invites = [dict(room=1, by="WWWWWWWWWWWW", names=["WWWWWWWWWWWW"] * 6, at=N.time.monotonic())]
        phone.overlay, phone.shown, wire.on = "invite", 0, True
        check()
        phone.overlay, wire.invites, phone.line = None, [], None
        for phone.settings.token in ("", "t"):
            for lobby.new in (False, True):
                for lobby.note in ("", long):
                    check()
        phone.settings.token, phone.line = "", wire
        wire.on = True
        table = phone.scene = M.Table(phone, wire)
        table.game.set_first(1)
        table.start_turn()
        table.toast = ["WWWWWWWWWWWW: " + "Wide words " * 18, 1]
        for phone.overlay in (None, "chat", "menu"):
            check()
        table.kick, phone.overlay = 1, "chat"
        check()
        phone.overlay = None
        table.finish()
        touch.go(3)
        check()
        phone.line = None
        phone.go_setup()


class Wire(net.Online):
    """A line that says whatever a screen needs."""
    def __init__(self):
        super().__init__("", "WWWWWWWWWWWW", (1, 2, 3), (4, 5, 6), token="t")
        self.ended = None
        self.people = [dict(name=f"{i:02}WWWWWWWWWW", state=s, body=(1, 2, 3), pips=(4, 5, 6))
                       for i, s in enumerate(["lobby", "waiting", "playing", "away"] * 4)]
        self.rooms = [dict(room=i, names=["WWWWWWWWWWWW"] * 6, playing=False, open=i < 4, mine=i == 0) for i in range(20)]
        self.players = [["WWWWWWWWWWWW", i > 3, (1, 2, 3), (4, 5, 6), i != 2] for i in range(5)]
        self.chat.extend(("WWWWWWWWWWWW", text) for text in ("W" * 200, "short", "many words " * 18) * 5)
        self.hall_chat.extend(self.chat)
        self.owner, self.unread = 0, 12

    def poll(self):
        pass


@pytest.mark.parametrize("phone_runs", [True, False])
def test_phone_and_pc_play_together(world, place, monkeypatch, phone_runs):
    touch, kinds = Touch(), []

    def make():
        kinds.append(1)
        return touch.phone if (len(kinds) == 1) == phone_runs else world()
    apps = N.connect(None, place, ("Ann", "Bo"), Rules(house=True), 1, make)
    N.begin(apps)
    assert isinstance(apps[0 if phone_runs else 1].scene, M.Table)
    N.play(apps, lambda: N.over(apps), dt=.2)
    assert N.state(apps[0].scene) == N.state(apps[1].scene)
    touch.phone.close()


def test_going_online_by_touch(touch, place):
    phone, asked = touch.phone, lambda: touch.platform.asked[0]
    touch.tap("Play online")
    touch.tap("I am new here")
    for hint, title, text in (("what the others see", "Name", "Zoe"), ("at least 8 characters", "Password", " zoe's secret "),
                              ("only needed this once", "Family code", N.CODE.replace("-", " ").title()),
                              ("game.example.com", "Server address", f"127.0.0.1:{place.port}")):
        touch.tap(hint)
        assert asked() == title
        touch.go(1, f"text {text}")
    assert phone.scene.password == " zoe's secret "
    touch.go()
    assert not any("secret" in t for t in touch.labels())
    touch.tap("Make account")

    def wait(label):
        end = N.time.monotonic() + 5
        while label not in touch.labels() and N.time.monotonic() < end:
            touch.go()
            N.time.sleep(.01)
        assert label in touch.labels(), sorted(touch.labels())
    wait("Nobody else right now.")
    touch.tap("Say something")
    touch.go(1, "text hello lobby")
    wait("hello lobby")
    touch.tap("New game")
    wait("Add computer")
    touch.tap("Add computer")
    wait("computer")
    touch.tap("Invite someone")
    wait("Online now")
    touch.go(1, "back")
    wait("Add computer")
    touch.tap("Say something")
    touch.go(1, "text hello from the phone")
    wait("hello from the phone")
    touch.tap("Start game")
    wait("Chat")
    touch.tap("Chat")
    assert phone.overlay == "chat"
    touch.go(1, "back")
    assert phone.overlay is None
    touch.go(1, "back")
    touch.tap("End game for everyone")
    wait("Add computer")
    touch.go(1, "back")
    wait("New game")
    touch.go(1, "back")
    assert isinstance(phone.scene, M.Setup) and phone.line.on
    phone.pause()
    [me] = place.server.people
    end = N.time.monotonic() + 5
    while me.here and N.time.monotonic() < end:
        N.time.sleep(.01)
    assert me.state == "away"
    touch.tap("Play online")
    wait("New game")
    while not me.here and N.time.monotonic() < end:
        touch.go()
        N.time.sleep(.01)
    assert me.state == "lobby"
    touch.tap("Account")
    touch.tap("Sign out")
    touch.go()
    assert "Sign in" in touch.labels()
    phone.close()


def test_invited_on_the_phone(touch, place, world):
    pc = world()
    N.enter(touch.phone, place, "Zoe")
    N.enter(pc, place, "PC")
    until(lambda: pc.scene.where == "hall" and pc.scene.others and touch.phone.scene.where == "hall", pc, touch.phone)
    touch.phone.go_setup()
    pc.scene.wire.invite("Zoe", Rules())
    until(lambda: touch.phone.overlay == "invite", pc, touch.phone)
    N.time.sleep(.65)
    touch.tap("Join")
    until(lambda: touch.phone.scene.where == "room" and len(pc.scene.wire.players) == 2, pc, touch.phone)
    touch.phone.close()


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
    def __getattr__(self, name): return lambda *a: 50.0
import os
phone = mobile.start(P(), sys.argv[1], False)
assert update.ASSET == "TenThousand.apk"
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
phone.settings.token = "t"; phone.overlay = None; phone.go_lobby("why"); go(); phone.settings.server = "x y"; phone.scene.connect(); go(3 and ""); go(); phone.close()
"""
    env = {**__import__("os").environ, "PYTHONPATH": f"{ROOT / 'android/app/src/main/python'}{__import__('os').pathsep}{ROOT}"}
    done = subprocess.run([sys.executable, "-c", code, str(tmp_path)], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
