"""The phone version: its own screens by touch, and phones against PCs."""
import random
import subprocess
import sys
from pathlib import Path

import pytest

from tests import test_net as N
from tests import test_rummy_net as RN
from tests.test_net import place, tick, until, world  # noqa: F401
from tenthousand import app as A
from tenthousand import mobile as M
from tenthousand import net, update
from tenthousand import rummy as R
from tenthousand import rummy_ai as AI
from tenthousand import rummy_table as T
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
    t = Touch()
    t.phone.go_setup()
    return t


def test_shaking_the_phone(touch):
    phone = touch.phone
    phone.settings.players = [A.seat("Ann"), A.seat("Bo")]
    touch.tap("Start game")
    t = phone.scene
    t.game.rng = random.Random(4)

    def shake(times):
        for _ in range(times):
            touch.go(2, "shake", dt=.05)
    shake(2)
    touch.go(20)
    assert t.hand is None and not t.thrown, "a bump is not shaking"
    shake(3)
    assert t.hand and t.hand.which == [0]
    shake(8)
    assert t.hand and not t.thrown, "as long as it is being shaken"
    touch.go(12)
    assert t.hand is None and list(t.thrown) == [0]
    while t.mode != "ready":
        if t.thrower is not None:
            shake(4)
            touch.go(12)
        touch.go()
    n = t.step
    phone.overlay = "menu"
    shake(6)
    assert t.hand is None
    phone.overlay = None
    shake(5)
    assert len(t.hand.dice) == 6 and touch.out.count("\nD\t") == 6
    touch.go(12)
    assert t.step == n + 1 and t.mode in ("rolling", "choose", "bust")


def test_shaking_with_a_finger(touch):
    phone = touch.phone
    t = phone.scene = M.FreeRoll(phone)
    t.game.rng = random.Random(4)
    touch.go()
    x, y = phone.ui.pt(*t.middle)
    touch.go(1, f"down {x} {y}")
    assert t.hand
    for i in range(8):
        touch.go(1, f"move {x + 150 * (i % 2)} {y}")
    touch.go(1, "up")
    assert t.step == 1 and t.mode == "rolling"
    while t.mode == "rolling":
        touch.go()
    touch.tap("Best pick")
    chosen = set(t.selected)
    assert chosen
    die = phone.ui.pt(*t.dice[min(chosen)].pos)
    touch.go(1, "down {} {}".format(*die))
    assert t.hand is None, "that is choosing a die"
    touch.go(1, "tap {} {}".format(*die))
    assert min(chosen) not in t.selected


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
            touch.tap("Roll your die") if table.thrower is not None else touch.go()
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


def rummy_by_touch(touch):
    """One step of a person who thinks like the computer but uses a finger."""
    t, game = touch.phone.scene, touch.phone.scene.game

    def press(x, y):
        x, y = touch.phone.ui.pt(x, y)
        touch.go(1, f"down {x} {y}", dt=0)
        touch.go(1, f"tap {x} {y}", dt=0)
    if game.phase == R.DRAW:
        at = AI.choose_draw(game) if random.random() < .8 else None
        if at is None:
            touch.tap("Draw" if game.deck else "Play on")
        else:
            x, y = next((x, y) for i, x, y in t.path_spots() if i == at)
            before = len(game.hand)
            press(x + 4, y + 30)
            assert t.aim == game.path[at] and len(game.hand) == before, "pointing alone takes nothing"
            n = len(game.path) - at
            touch.tap(f"Take the {R.RANKS[R.rank(game.path[at])]}" if n == 1 else f"Pick up {n}")
        return
    play = AI.choose_play(game)
    cards, target = play or ([AI.choose_discard(game)], None)
    for card in cards:
        x, y = next((x, y) for c, x, y in t.hand_spots() if c == card)
        press(x + 5, y + 30)
        assert card in t.selected
    touch.tap("Lay down" if play else "Discard")
    if play and t.choice:
        touch.tap(t.place_name(target))


@pytest.mark.parametrize("size,computers", [((1080, 2340), 2), ((720, 1280), 5), ((1600, 2000), 1)])
def test_rummy_by_touch(touch, size, computers):
    touch.size = size
    phone = touch.phone
    phone.settings.rummy.update(target=150, computers=computers)
    touch.go(1, "back")
    touch.tap("Rummy")
    touch.tap("Hard")
    touch.tap("Start game")
    t = phone.scene
    assert isinstance(t, M.RummyTable) and len(t.game.names) == computers + 1 and t.level is AI.HARD
    t.game.rng = t.rng = random.Random(computers)
    for _ in range(30_000):
        if t.mode == "over":
            touch.go()
            if t.game.winners:
                break
            touch.tap("Sudden death" if t.game.tied and t.game.sudden else "Next round")
        elif t.mine:
            rummy_by_touch(touch)
        else:
            touch.go()
    assert t.game.winners
    touch.tap("Play again")
    assert isinstance(phone.scene, M.RummyTable) and phone.scene is not t
    touch.go(1, "back")
    touch.tap("Rules")
    touch.tap("Back")
    touch.tap("Scores")
    touch.tap("Close")
    touch.go(1, "back")
    touch.tap("End game, change setup")
    assert isinstance(phone.scene, M.RummySetup)
    touch.tap("500" if phone.settings.rummy["target"] != 500 else "300")
    touch.tap(str(phone.settings.rummy["target"]))
    if touch.platform.asked:
        touch.go(1, "text 7x5")
        assert phone.settings.rummy["target"] == 75
    touch.go(1, "back")
    assert isinstance(phone.scene, M.Home)


@pytest.mark.parametrize("phone_runs", [True, False])
def test_rummy_phone_against_pc(world, place, monkeypatch, phone_runs):
    monkeypatch.setattr(RN.RM, "PACE", dict.fromkeys(RN.RM.PACE, .01))
    random.seed(2)
    touch, kinds = Touch(), []

    def make():
        kinds.append(1)
        app = touch.phone if (len(kinds) == 1) == phone_runs else world()
        app.settings.game = "rummy"
        app.settings.rummy.update(target=100, sudden=True)
        return app
    apps = N.connect(None, place, ("Ann", "Bo"), Rules(), 1, make)
    apps[0].scene.wire.say(t="start")
    until(lambda: all(isinstance(a.scene, T.RummyTable) for a in apps), *apps)
    assert isinstance(touch.phone.scene, M.RummyTable)
    RN.play(apps, lambda: all(a.scene.mode == "over" and a.scene.game.winners for a in apps))
    assert apps[0].scene.game.rounds == apps[1].scene.game.rounds
    touch.go(3)
    touch.phone.close()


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
    touch.tap("Computers & rules")
    touch.tap("Hard")
    assert phone.settings.rules.level == "hard"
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
    assert isinstance(phone.scene, M.Home) and "leave" not in platform.log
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
        phone.go_home()
        for phone.line in (None, Wire()):
            check()
        phone.line = None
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
        phone.overlay, phone.book = "records", "rummy"
        check()
        phone.book = "dice"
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
        wire.invites = [dict(room=1, by="WWWWWWWWWWWW", game="rummy", names=["WWWWWWWWWWWW"] * 6, at=N.time.monotonic())]
        phone.overlay, phone.shown, wire.on = "invite", 0, True
        check()
        phone.overlay, wire.invites, wire.room, wire.games = None, [], None, {"dice", "rummy"}
        lobby.view, lobby.guest = "new", "WWWWWWWWWWWW"
        for phone.settings.game in ("dice", "rummy"):
            check()
        wire.room, lobby.view, wire.game, wire.rules = 1, "", "rummy", T.RummyRules(100_000, "medium", True)
        check()
        match = RN.RM.RummyMatch([p[0] for p in wire.players], wire.rules, lambda: 0, random.Random(1))
        for wire.you in (0, 1):
            wire.view = match.view(wire.you, True)
            cards = phone.scene = M.RummyTable.online(phone, wire)
            for cards.wait, cards.news in ((9, ["WWWWWWWWWWWW took the queen of diamonds and 10 more."] * 3), (0, [])):
                for phone.overlay in (None, "chat", "menu", "scoring", "pad"):
                    check()
        phone.overlay, wire.game, wire.rules = None, "dice", Rules()
        cards = phone.scene = M.RummyTable(phone, ["WWWWWWWWWWWW"] * 6, 100_000, random.Random(1), "medium", True)
        cards.game.hands[0] = [*range(20)]
        cards.game.path = [*range(20, 50)]
        cards.game.totals, cards.game.rounds = [99_995] * 6, [[(1000, 500, -1000)] * 6] * 60
        cards.wait, cards.game.current, cards.toast = 0, 0, ["W" * 80, 9]
        cards.choice = [None, None, None, None]
        for phone.overlay in (None, "pad"):
            check()
        phone.overlay, cards.choice = None, []
        cards.game.totals = [99_995] * 6
        cards.game.finish(1)
        cards.game.totals = [100_000] * 6
        cards.mode = "over"
        check()
        cards.start_sudden()
        check()
        touch.go(100)
        cards.pick(2)
        touch.go(60)
        check()
        cards.game.champion, cards.mode = 3, "over"
        check()
        phone.go_rummy()
        phone.settings.rummy.update(computers=5, target=100_000)
        for phone.settings.rummy["level"] in AI.LEVELS:
            check()
        lobby = M.OnlineLobby(phone)
        phone.scene, phone.line = lobby, None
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
        self.rooms = [dict(room=i, game="rummy" if i % 2 else "dice", names=["WWWWWWWWWWWW"] * 6, playing=False, open=i < 4, mine=i == 0) for i in range(20)]
        self.players = [["WWWWWWWWWWWW", i > 3, (1, 2, 3), (4, 5, 6), i != 2] for i in range(5)]
        self.wearing = [""] * 5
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
    touch.tap("Open game")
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
    assert isinstance(phone.scene, M.Home) and phone.line.on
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
        if t.mode == "off_wait": t.throw_mine()
        elif t.human and t.mode == "ready": t.do("roll")
        elif t.human and t.mode == "choose": t.pick_best(); go(); t.do("keep", t.selected)
for phone.overlay in ("menu", "scoring", "records", "pad"): go()
phone.overlay = None; phone.go_rummy(); go()
t = phone.scene = mobile.RummyTable(phone, ["A", "B", "C"], 100, level="hard", sudden=True)
for _ in range(20000):
    go()
    if t.mode == "sudden": t.pick(0); t.duel.best and t.turned == 1 and t.sudden_next(t.duel.best)
    elif t.mode == "over" and t.game.winners: break
    elif t.mode == "over": t.next_step()[1]()
    elif t.mine: t.think()
assert t.game.winners
for phone.overlay in ("menu", "scoring", "pad"): go()
phone.settings.token = "t"; phone.overlay = None; phone.go_lobby("why"); go(); phone.settings.server = "x y"; phone.scene.connect(); go(3 and ""); go(); phone.close()
"""
    env = {**__import__("os").environ, "PYTHONPATH": f"{ROOT / 'android/app/src/main/python'}{__import__('os').pathsep}{ROOT}"}
    done = subprocess.run([sys.executable, "-c", code, str(tmp_path)], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
