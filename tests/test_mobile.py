"""The phone version: its own screens by touch, and phones against PCs."""
import random
import time
import subprocess
import sys
from pathlib import Path

import pytest

from tests import test_domino_net as DN
from tests import test_net as N
from tests import test_rummy_net as RN
from tests import test_spades_net as SN
from tests.test_net import place, tick, until, world  # noqa: F401
from tenthousand import app as A
from tenthousand import domino as D
from tenthousand import domino_ai as DA
from tenthousand import domino_table as DT
from tenthousand import holdem as H
from tenthousand import holdem_match as HM
from tenthousand import mobile as M
from tenthousand import emojis as E
from tenthousand import net, update
from tenthousand import rummy as R
from tenthousand import rummy_ai as AI
from tenthousand import rummy_table as T
from tenthousand import spades as G
from tenthousand import spades_ai as GA
from tenthousand import spades_table as GT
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
            elif kind == "N":                   # a picture of a game
                x, y, w, h = map(float, a[:4])
                found[a[6]] = x + w / 2, y + h / 2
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


def domino_by_touch(touch, rng):
    """One step of a person who plays with a finger: by tapping twice, by pulling, or with the button."""
    s, g, ui = touch.phone.scene, touch.phone.scene.game, touch.phone.ui
    move, before = DA.choose(g, rng, DA.HARD), len(g.yard)

    def at(x, y):
        return "{} {}".format(*ui.pt(x, y))

    def press(x, y):
        touch.go(1, f"down {at(x, y)}", dt=0)
        touch.go(1, f"up\ntap {at(x, y)}", dt=0)
    if not move:
        spots = s.yard_spots()
        if g.can_draw and rng.random() < .5:
            press(*spots[rng.randrange(len(spots))][1:3])
        else:
            touch.tap("Take a tile" if g.can_draw else "Knock")
        assert len(g.yard) < before or g.phase == D.OVER or g.current != 0
        return
    tile, side = move
    x, y = next((x, y) for t, x, y, _ in s.hand_spots() if t == tile)
    if rng.random() < .3:
        touch.go(1, f"down {at(x, y)}", dt=0)
        touch.go(1, f"move {at(x, y - 60)}", dt=0)
        assert s.picked == tile and s.pulled
        tx, ty = next((x, y) for k, x, y, *_ in s.targets() if k == side)
        touch.go(1, f"move {at(tx, ty + 70)}", dt=0)
        assert g.last != tile, "not before the finger is up"
        touch.go(1, "up", dt=0)
    else:
        press(x, y)
        assert s.picked == tile
        targets = s.targets()
        if len(targets) == 1 and rng.random() < .5:
            touch.tap("Play it")
        else:
            press(*next((x, y) for k, x, y, *_ in targets if k == side))
    assert g.last == tile and tile not in g.hands[0]


@pytest.mark.parametrize("size, kind, computers, partners", [((1080, 2340), "All Fives", 3, True), ((720, 1280), "Cross", 4, False),
                                                             ((1600, 2000), "Draw", 1, False), ((720, 1280), "Fives and Threes", 1, False)])
def test_dominoes_by_touch(touch, size, kind, computers, partners):
    touch.size, rng = size, random.Random(4)
    phone = touch.phone
    phone.settings.domino.update(computers=computers, partners=partners, target=60)
    touch.go(1, "back")
    touch.tap("Dominoes")
    touch.tap(kind)
    touch.tap("Hard")
    touch.tap("Start game")
    s = phone.scene
    assert isinstance(s, M.DominoTable) and s.game.rules.name == kind and len(s.game.names) == computers + 1 and s.level is DA.HARD
    for _ in range(30_000):
        if s.mode == "over":
            touch.go()
            if s.game.winners:
                break
            touch.tap("Next hand")
        elif s.mine:
            domino_by_touch(touch, rng)
        else:
            touch.go()
        if len(s.game.line) > 2:                    # nothing lies on top of something else
            x, y, w, h = s.BOARD
            assert all(x <= a <= x + w and y <= b <= y + h for a, b, _ in s.table[1].values())
    assert s.game.winners
    touch.tap("Play again")
    assert isinstance(phone.scene, M.DominoTable) and phone.scene is not s
    touch.tap("Scores")
    touch.tap("Close")
    touch.go(1, "back")
    touch.tap("End game, change setup")
    assert isinstance(phone.scene, M.DominoSetup)
    touch.tap("150")
    touch.tap("150")
    if touch.platform.asked:
        touch.go(1, "text 7x5")
        assert phone.settings.domino["target"] == 75
    touch.tap("Rules")
    touch.tap("Back")
    touch.tap("Colors")
    touch.tap("Backs")
    phone.scene.set_color((1, 2, 3))
    touch.tap("Done")
    assert A.Settings().tiles[4] == (1, 2, 3) and phone.overlay is None
    touch.go(1, "back")
    assert isinstance(phone.scene, M.Home)


def test_many_tiles_still_fit_under_a_finger(touch):
    phone = touch.phone
    s = phone.scene = M.DominoTable(phone, ["Ann", "Ruby"], kind="draw", rng=random.Random(1))
    for size in ((720, 1280), (1080, 2340)):
        touch.size = size
        touch.go()
        for n in range(1, 25):
            s.game.hands[0] = list(range(n))
            spots = s.hand_spots()
            assert len(spots) == n and all(w >= 42 for *_, w in spots)
            for k, (_, x, y, w) in enumerate(spots):
                assert w / 2 <= x <= 720 - w / 2 and phone.ui.H - 330 < y - w and y + w < phone.ui.H - 106
                assert all(abs(x - x2) >= w or abs(y - y2) >= 2 * w for _, x2, y2, _ in spots[:k])


@pytest.mark.parametrize("phone_runs", [True, False])
def test_dominoes_phone_against_pc(world, place, monkeypatch, phone_runs):
    monkeypatch.setattr(DN.DM, "PACE", dict.fromkeys(DN.DM.PACE, .01))
    touch, kinds = Touch(), []

    def make():
        kinds.append(1)
        app = touch.phone if (len(kinds) == 1) == phone_runs else world()
        app.settings.game = "domino"
        app.settings.domino.update(kind="fives", target=50, partners=True)
        return app
    apps = N.connect(None, place, ("Ann", "Bo"), Rules(), 2, make)
    touch.go()
    assert any(" and " in text for text in touch.labels()), "who plays with whom"
    if phone_runs:
        before = [p[0] for p in touch.phone.line.players]
        touch.tap("Change partners")
        until(lambda: [p[0] for p in touch.phone.line.players] != before, *apps)
    apps[0].scene.wire.say(t="start")
    until(lambda: all(isinstance(a.scene, DT.DominoTable) for a in apps), *apps)
    assert isinstance(touch.phone.scene, M.DominoTable)
    DN.play(apps, lambda: all(a.scene.mode == "over" and a.scene.game.winners for a in apps))
    DN.same(apps, place)
    assert apps[0].scene.game.rounds == apps[1].scene.game.rounds
    touch.go(3)
    touch.phone.close()


def test_choosing_dominoes_in_the_lobby(world, place):
    touch = Touch()
    N.enter(touch.phone, place, "Ann")
    until(lambda: touch.phone.scene.where == "hall", touch.phone)
    touch.tap("New game")
    touch.tap("Dominoes")
    touch.tap("Cross")
    touch.tap("Open game")
    until(lambda: touch.phone.scene.where == "room", touch.phone)
    assert place.room.rules.kind == "cross"
    touch.tap("Rules")
    touch.tap("Back")
    touch.phone.close()


@pytest.mark.parametrize("size, jokers", [((1080, 2340), True), ((720, 1280), False), ((1600, 2000), True)])
def test_spades_by_touch(touch, size, jokers):
    touch.size, rng = size, random.Random(4)
    phone = touch.phone
    phone.settings.spades.update(jokers=jokers, target=250)
    touch.go(1, "back")
    touch.tap("Spades")
    assert "Add computer" not in touch.labels()
    touch.tap("Medium")
    touch.tap("Start game")
    s, g, ui, blind = phone.scene, phone.scene.game, phone.ui, 0
    assert isinstance(s, M.SpadesTable) and s.level is GA.LEVELS["medium"] and g.jokers == jokers

    def press(card):
        x, y = next((x, y) for c, x, y in s.hand_spots() if c == card)
        at = "{} {}".format(*ui.pt(x + 14, y + 30))
        touch.go(1, f"down {at}", dt=0)
        touch.go(1, f"up\ntap {at}", dt=0)
    for _ in range(40_000):
        if s.mode == "over":
            touch.go()
            if g.winners:
                break
            if not blind:
                g.totals[:] = [-30, 90]
            touch.tap("Next hand")
        elif s.bidding:
            if g.may_blind(0):
                blind += 1
                assert not s.seen and "Your bid" not in touch.labels()
                touch.tap("Look at my cards")
            else:
                n = GA.choose_bid(g, rng, GA.HARD)
                touch.tap("Nil" if n == 0 else f"{n}")
                touch.tap("Bid nil: no trick" if n == 0 else f"Bid {n}")
                assert g.bids[0] == n
        elif s.mine:
            card, legal = GA.choose(g, rng, GA.HARD), g.legal()
            wrong = [c for c in g.hands[0] if c not in legal]
            if wrong:
                press(rng.choice(wrong))
                assert s.toast and s.picked is None and len(g.hands[0]) == len(legal) + len(wrong)
            press(card)
            assert s.picked == card and card in g.hands[0], "the first tap only picks it"
            press(card) if rng.random() < .5 else touch.tap("Play it")
            assert card not in g.hands[0]
        else:
            touch.go()
    assert g.winners and blind
    touch.tap("Play again")
    assert isinstance(phone.scene, M.SpadesTable) and phone.scene is not s
    touch.tap("Scores")
    touch.tap("Close")
    touch.go(1, "back")
    touch.tap("End game, change setup")
    touch.tap("Rules")
    touch.tap("Back")
    touch.tap("300")
    assert phone.settings.spades["target"] == 300
    touch.go(1, "back")
    assert isinstance(phone.scene, M.Home)


@pytest.mark.parametrize("phone_runs", [True, False])
def test_spades_phone_against_pc(world, place, monkeypatch, phone_runs):
    monkeypatch.setattr(SN.SM, "PACE", dict.fromkeys(SN.SM.PACE, .01))
    monkeypatch.setattr(SN.S, "TALK", (10_000, 1000))
    touch, kinds = Touch(), []

    def make():
        kinds.append(1)
        app = touch.phone if (len(kinds) == 1) == phone_runs else world()
        app.settings.game = "spades"
        app.settings.spades.update(target=100, jokers=True)
        return app
    apps = N.connect(None, place, ("Ann", "Bo"), Rules(), 0, make)
    touch.go()
    assert "Ann and Bo" in touch.labels(), "who plays with whom"
    assert ("Change partners" in touch.labels()) == phone_runs
    if phone_runs:
        touch.tap("Change partners")
        until(lambda: touch.phone.scene.sides == ["Ann and a computer", "Bo and a computer"], *apps)
        touch.go()
        assert "Bo and a computer" in touch.labels()
        touch.tap("Change partners")
        until(lambda: "Ann and Bo" in touch.phone.scene.sides, *apps)
    apps[0].scene.wire.say(t="start")
    until(lambda: all(isinstance(a.scene, GT.SpadesTable) for a in apps), *apps)
    assert isinstance(touch.phone.scene, M.SpadesTable)
    SN.play(apps, lambda: all(a.scene.mode == "over" and a.scene.game.winners for a in apps))
    SN.same(apps, place)
    touch.go(3)
    touch.phone.close()


def test_choosing_spades_in_the_lobby(world, place):
    touch = Touch()
    N.enter(touch.phone, place, "Ann")
    until(lambda: touch.phone.scene.where == "hall", touch.phone)
    touch.tap("New game")
    touch.tap("Spades")
    touch.tap("Hard")
    touch.tap("Open game")
    until(lambda: touch.phone.scene.where == "room", touch.phone)
    assert place.room.rules.level == "hard"
    touch.tap("Rules")
    touch.tap("Back")
    touch.tap("Start game")
    until(lambda: isinstance(touch.phone.scene, M.SpadesTable), touch.phone)
    touch.phone.close()


def test_emojis_on_the_phone(world, place, tmp_path):
    """From the server to the phone, to a PC and back, in the lobby and over a table."""
    from tests.test_emojis import make          # which needs this file
    place.server.emojis = E.Folder(make(tmp_path / "em"))
    pc, touch = world(), Touch()
    phone = touch.phone
    N.enter(phone, place, "Ann")
    N.enter(pc, place, "Bo")
    until(lambda: phone.ui.emotes and pc.ui.emotes, phone, pc)
    about = phone.ui.emotes.emojis.all["happy-ace"]

    def drawn():
        touch.go(dt=.001)
        return [line.split("\t")[1:] for line in touch.out.split("\n") if line.startswith("E\t")]

    def press(at):
        x, y = (float(v) for v in at[:2])
        touch.go(1, f"down {x} {y}", dt=.001)
        touch.go(1, f"tap {x} {y}", dt=.001)
    press(drawn()[0])                                   # the button next to the chat
    assert phone.overlay == "emojis"
    press(drawn()[-1])
    assert phone.overlay is None
    until(lambda: "Ann" in pc.ui.emotes.now and "Ann" in phone.ui.emotes.now, phone, pc)
    assert ("sound", f"happy-ace-{about.digest}.sound") in touch.platform.log
    until(lambda: not phone.ui.emotes.now, phone, pc)
    phone.settings.sound = False
    touch.platform.log.clear()
    pc.ui.emotes.to = "hall"
    pc.ui.emotes.send("happy-ace")
    until(lambda: "Bo" in phone.ui.emotes.now, phone, pc)
    assert not touch.platform.log
    size = touch.size
    for go in (phone.go_setup, phone.go_rummy, phone.go_holdem, phone.go_domino, phone.go_spades):
        go()
        touch.tap("Start game")
        touch.go(1, f"tap {size[0] / 2} {size[1] / 2}")
        phone.intro = None
        small = drawn()
        assert len(small) == 1, go
        press(small[0])
        assert phone.overlay == "emojis", go
        press(drawn()[-1])
        assert phone.overlay is None and max(float(a[2]) for a in drawn()) < 600
        time.sleep(.3)                      # an emoji goes by the clock, like its sound
        touch.go(1)
        large = max(drawn(), key=lambda a: float(a[2]))
        assert float(large[2]) > 400 and large[7] == f"emoji-{about.digest}"
        half = float(large[2]) / 2
        assert half <= float(large[0]) <= size[0] - half and half <= float(large[1]) <= size[1] - half
        touch.platform.paint(A.pygame.Surface(size).convert_alpha(), touch.out)
        until(lambda: not phone.ui.emotes.now, phone, pc)
    phone.close()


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


def bet(touch):
    """Whatever the buttons of the table offer."""
    touch.go()
    low = touch.phone.ui.pt(0, touch.phone.ui.H - 120)[1]       # below the table, where it may say the same
    live = {t: at for t, at in touch.labels().items() if at[1] > low or t in ("Min", "½ pot", "Pot", "+")}
    raises = [t for t in live if t.startswith(("Raise to ", "Bet ", "All in "))]
    if raises and random.random() < .5:
        if "Pot" in live and random.random() < .5:
            touch.tap(random.choice(("Min", "½ pot", "Pot", "+")))
            raises = [t for t in touch.labels() if t.startswith(("Raise to ", "Bet ", "All in "))]
        touch.tap(raises[-1])
    else:
        touch.tap(next(t for t in live if t == "Check" or t.startswith(("Call ", "All in "))))


@pytest.mark.parametrize("size,computers", [((1080, 2340), 3), ((720, 1280), 5), ((1600, 2000), 1)])
def test_holdem_by_touch(touch, size, computers):
    touch.size = size
    phone = touch.phone
    phone.settings.holdem.update(computers=computers)
    touch.go(1, "back")
    touch.tap("Texas Hold ’Em")
    touch.tap("500")
    touch.tap("every 5")
    touch.tap("Medium")
    touch.tap("Start game")
    t = phone.scene
    assert isinstance(t, M.HoldemTable) and len(t.game.names) == computers + 1 and t.game.rise == 5 and t.game.chips == 500
    for _ in range(30_000):
        if t.mode == "over":
            break
        if t.mine:
            bet(touch)
        elif t.steps:
            touch.go()
            touch.tap(t.steps[0][0]) if t.steps and t.steps[0][2] else None
        else:
            touch.go()
    assert t.game.winners
    touch.go(3)
    touch.tap("Last hand")
    touch.tap("Back")
    touch.tap("Play again")
    assert isinstance(phone.scene, M.HoldemTable) and phone.scene is not t
    touch.tap("Log")
    touch.tap("Close")
    touch.go(1, "back")
    touch.tap("Rules")
    touch.tap("The hands")
    assert "Royal flush" in (touch.go() and touch.labels())
    touch.tap("Back")
    touch.go(1, "back")
    touch.tap("End game, change setup")
    assert isinstance(phone.scene, M.HoldemSetup)
    touch.tap("Pro")
    touch.go()
    assert "Your pro purse is kept on the server" in touch.labels()


def test_sliding_the_bet_with_a_finger(touch):
    phone = touch.phone
    t = phone.scene = M.HoldemTable(phone, ["Ann", "Bo", "Cy"], 1000, 0, False, random.Random(1), "easy")
    while not t.mine:
        touch.go()
    touch.go()
    least, most = t.limits()
    at = lambda x: "{} {}".format(*phone.ui.pt(x, phone.ui.H - 145))
    touch.go(1, f"down {at(130)}")
    assert t.sliding and t.bet == least
    touch.go(1, f"move {at(360)}")
    middle = t.bet
    assert least < middle < most
    touch.go(1, f"move {at(700)}")
    assert t.bet == most == 1000
    touch.go(1, "up")
    touch.go(3)
    assert not t.sliding and t.bet == most, "it stays when the finger is gone"
    touch.go(1, f"down {at(360)}")
    touch.go(1, f"tap {at(360)}")
    touch.go(2)
    assert t.bet == middle, "a tap is enough"
    touch.tap("−")
    assert t.bet == middle - t.game.small


@pytest.mark.parametrize("pro", [True, False])
def test_holdem_phone_against_pc(world, place, monkeypatch, pro):
    monkeypatch.setattr(HM, "PACE", {k: (.01, .02) if k == "think" else .03 for k in HM.PACE})
    touch, pc = Touch(), world()
    phone = touch.phone
    N.enter(phone, place, "Zoe")
    N.enter(pc, place, "PC")
    until(lambda: pc.scene.where == "hall" and phone.scene.where == "hall" and phone.line.purse and pc.line.purse and pc.line.people, phone, pc)
    phone.settings.holdem.update(tier="pro" if pro else "casual", buy=300, small=5, big=10, limit=True)
    touch.tap("New game")
    touch.tap("Texas Hold ’Em")
    touch.tap("Open game")
    until(lambda: pc.line.rooms, phone, pc)
    pc.line.join(pc.line.rooms[0]["room"])
    until(lambda: len(phone.line.players) == 2, phone, pc)
    touch.tap("Add computer")
    until(lambda: len(phone.line.players) == 3, phone, pc)
    touch.tap("Start game")
    until(lambda: all(getattr(a.scene, "KEY", "") == "holdem" and a.scene.wire for a in (phone, pc)), phone, pc)
    t, room = phone.scene, place.room
    assert isinstance(t, M.HoldemTable) and t.pro == pro

    def play(*who):
        for a in who or (phone, pc):
            if a.scene.mine:
                due = a.scene.game.to_call      # not so much that both are out of chips before the end
                a.scene.act(H.FOLD if due > 20 else H.CALL if due else H.CHECK)
        return t.game.hand_no > 2 or t.game.winners
    until(play, phone, pc, seconds=30, dt=.3)
    if not pro:
        phone.close()
        return
    until(lambda: (play(pc), t.mine)[1], phone, pc, seconds=30, dt=.3)
    if not t.game.put[t.ME]:
        t.act(H.RAISE, t.limits()[0])
        until(lambda: t.asked <= 0, phone, pc)
    if t.game.phase != H.OVER and t.ME in t.game.live:
        touch.tap("Leave")
        assert phone.scene is t and "Sure?" in (touch.go() and touch.labels()), "there is something to lose"
        touch.tap("Sure?")
    else:
        t.quit_game()
    assert isinstance(phone.scene, M.HoldemSetup)
    until(lambda: phone.line.purse["table"] == 0, phone, pc)
    until(lambda: phone.overlay == "months", phone, pc)
    touch.tap("Back")
    assert phone.overlay is None and room.seats
    phone.close()


@pytest.mark.parametrize("game", ["dice", "rummy", "holdem", "spades"])
def test_watching_on_the_phone(world, place, game):
    touch, pc = Touch(), world()
    phone = touch.phone
    pc.settings.game = game
    N.enter(phone, place, "Zoe")
    N.enter(pc, place, "PC")
    until(lambda: pc.scene.where == "hall" and phone.scene.where == "hall", phone, pc)
    pc.scene.new_game()
    until(lambda: pc.line.room is not None, phone, pc)
    pc.scene.add_computer()
    until(lambda: len(pc.line.players) == 2, phone, pc)
    pc.line.say(t="start")
    until(lambda: phone.line.rooms and phone.line.rooms[0]["watch"], phone, pc)
    touch.tap("Watch")
    until(lambda: phone.line.watching and phone.scene.wire, phone, pc)
    N.tick(phone, pc)
    until(lambda: pc.line.watchers == ["Zoe"], phone, pc)
    pc.line.talk("Look at this")
    until(lambda: phone.line.unread == 1, phone, pc)
    touch.go()
    touch.tap("Chat 1")
    assert "Watching: Zoe" in (touch.go() and touch.labels()) and "Look at this" in touch.labels()
    touch.tap("Say something")
    touch.go(1, "text Wow")
    until(lambda: pc.line.chat and pc.line.chat[-1] == ("Zoe", "Wow"), phone, pc)
    touch.tap("Lobby")
    touch.tap("Say something")
    touch.go(1, "text Anyone?")
    until(lambda: pc.line.hall_chat and pc.line.hall_chat[-1] == ("Zoe", "Anyone?"), phone, pc)
    touch.tap("Back to game")
    if game == "dice":
        touch.go(1, "back")
    touch.tap("Stop watching")
    until(lambda: phone.line.room is None and isinstance(phone.scene, M.OnlineLobby), phone, pc)
    until(lambda: not pc.line.watchers, phone, pc)
    phone.close()


def test_choosing_the_picture_next_to_my_name(touch, place):
    phone = touch.phone
    N.enter(phone, place, "Zoe")
    until(lambda: phone.scene.where == "hall" and phone.line.skins is None, phone)
    touch.go(3)
    cfg = phone.settings
    cfg.skins, cfg.show = {"star": ("Star", "0" * 16)}, ["star"]
    phone.scene.view = "account"
    touch.tap("Avatar: none")
    assert cfg.face == "star" and "Avatar: Star" in (touch.go() and touch.labels())
    phone.close()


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
        wire.games, wire.can, wire.purse, phone.settings.game = set(net.GAMES), {"pro", "hall", "watch"}, dict(PURSE), "holdem"
        poker = phone.settings.holdem
        for poker["tier"], poker["buy"], poker["limit"] in (("casual", 500, False), ("pro", 100_000, True), ("pro", 100, False)):
            check()
        lobby.view = "account"
        phone.settings.show, phone.settings.skins = ["star"], {"star": ("W" * 20, "0" * 16)}
        phone.settings.face = "star"
        check()
        phone.settings.show, phone.settings.skins, phone.settings.face, lobby.view = [], {}, "", ""
        check()
        phone.go_holdem()
        phone.series = wire
        poker["computers"] = 5
        for poker["tier"] in ("casual", "pro"):
            for poker["level"] in AI.LEVELS:
                check()
            for phone.overlay in ("months", "scoring", "records"):
                phone.book = "holdem"
                for phone.help_hands in (False, True):
                    check()
            phone.overlay, phone.book = None, "dice"
        phone.line = None
        check()
        phone.line = wire
        wire.purse["news"] = {"month": "2026-09", "ranking": [("W" * 12, 9_999_999, (1, 2, 3), (4, 5, 6), "", "")] * 6}
        touch.go(100)
        phone.scene.stage.skip()
        check()
        phone.scene.stage, wire.purse["news"] = None, None
        wire.room, wire.game, wire.rules = 1, "holdem", HM.HoldemRules(True, 100_000, 0, False, "easy", 5000, 5000, 5000, True)
        lobby = phone.scene = M.OnlineLobby(phone)
        check()
        phone.settings.game, seats = "dice", wire.players
        wire.players = [["WWWWWWWWWWWW", i > 3, (1, 2, 3), (4, 5, 6), i != 2] for i in range(6)]
        wire.wearing, wire.watchers = [""] * 6, ["WWWWWWWWWWWW"] * 9
        for wire.you in (0, 1, -1):
            wire.watching = wire.you < 0
            match = HM.HoldemMatch([p[0] for p in wire.players], wire.rules, lambda: 0, random.Random(2))
            wire.view = match.view(wire.you if wire.you >= 0 else None, True)
            poker = phone.scene = M.HoldemTable.online(phone, wire)
            for poker.wait in (9, 0):
                for poker.leaving in (0, 3):
                    for phone.overlay in (None, "pad", "menu", "scoring"):
                        check()
                    for phone.in_hall in (False, True):
                        phone.overlay = "chat"
                        check()
            phone.overlay = None
            poker.toast = ["That folds your hand, and the 1,000,000 you put in are lost. Press again to leave.", 9]
            check()
            poker.toast = None
        wire.players, wire.wearing, wire.watchers, wire.watching = seats, [""] * 5, [], False
        for n in range(2, 7):
            poker = phone.scene = M.HoldemTable(phone, ["WWWWWWWWWWWW"] * n, 5000, 5, True, random.Random(n), "easy")
            while poker.mode != "over":
                if poker.mine:
                    check()
                    poker.act(H.RAISE, poker.limits()[1]) if poker.game.can_raise and poker.game.hand_no % 2 else poker.act(H.CALL if poker.game.to_call else H.CHECK)
                elif poker.game.phase == H.OVER and poker.after > poker.reveal:
                    check()
                    poker.skip_game() if poker.ME in poker.game.gone else poker.game.winners or poker.next_hand()
                touch.go()
            touch.go(3)
            check()
            poker.details = True
            check()
        phone.settings.game = "dice"
        wire.room, lobby.view, wire.game, wire.rules = 1, "", "rummy", T.RummyRules(100_000, "medium", True)
        check()
        match = RN.RM.RummyMatch([p[0] for p in wire.players], wire.rules, lambda: 0, random.Random(1))
        for wire.you in (0, 1):
            wire.view = match.view(wire.you, True)
            cards = phone.scene = M.RummyTable.online(phone, wire)
            for cards.wait, cards.news in ((9, ["WWWWWWWWWWWW took the queen of diamonds and 10 more."] * 3), (0, [])):
                for phone.overlay in (None, "chat", "menu", "scoring", "pad"):
                    check()
        seats, wire.game, wire.rules = wire.players, "spades", SN.SM.SpadesRules(10_000, "medium", True)
        wire.players = [["WWWWWWWWWWWW", i > 2, (1, 2, 3), (4, 5, 6), i != 1] for i in range(4)]
        wire.holding, phone.overlay = [""] * 4, None
        for wire.room, phone.scene in ((1, M.OnlineLobby(phone)),):
            check()
        for wire.you in (0, 1, -1):
            wire.watching = wire.you < 0
            match = SN.SM.SpadesMatch([p[0] for p in wire.players], wire.rules, lambda: 0, random.Random(3))
            game = match.game
            game.totals, game.bags = [-1230, 9_990], [9, 9]
            game.looked = [True, False, True, True]
            for step in range(3):
                wire.view = match.view(wire.you if wire.you >= 0 else None, True)
                cards = phone.scene = M.SpadesTable.online(phone, wire)
                cards.wait, cards.news, cards.toast = 0, ["WWWWWWWWWWWW & WWWWWWWWWWWW made their bid of 13."], ["WWWWWWWWWWWW & WWWWWWWWWWWW made their bid of 13.", 9]
                for phone.overlay in (None, "chat", "menu", "scoring", "pad"):
                    check()
                phone.overlay = None
                if step == 0:
                    for n in (13, 0, 13):
                        game.looked[game.current] = True
                        game.bid(n)
                elif step == 1:
                    game.looked[game.current] = True
                    game.bid(0)
                    while game.phase != G.OVER:
                        game.play(game.legal()[0])
            check()
            cards.game.winner, cards.details, cards.broken = 1, True, 3
            check()
        wire.players, wire.you, wire.watching, wire.holding = seats, 1, False, []
        phone.go_spades()
        phone.settings.spades.update(target=10_000)
        for phone.settings.spades["level"] in GA.LEVELS:
            check()
        lobby = phone.scene = M.OnlineLobby(phone)
        wire.room, lobby.view, phone.settings.game = None, "new", "spades"
        check()
        wire.room, lobby.view, phone.settings.game = 1, "", "dice"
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


PURSE = {"chips": 9_999_999, "table": 100_000, "daily": 100_000, "high": 9_999_999, "hands": 99_999, "won": 99_999, "pot": 999_999, "beat": [],
         "month": "2026-09", "ranking": [("WWWWWWWWWWWW", 9_999_999, 9_999_999)] * 8, "past": [("2026-09", "WWWWWWWWWWWW", 9_999_999)] * 12,
         "peaks": [("WWWWWWWWWWWW", 9_999_999)] * 12, "news": None}


class Wire(net.Online):
    """A line that says whatever a screen needs."""
    def __init__(self):
        super().__init__("", "WWWWWWWWWWWW", (1, 2, 3), (4, 5, 6), token="t")
        self.ended = None
        self.people = [dict(name=f"{i:02}WWWWWWWWWW", state=s, body=(1, 2, 3), pips=(4, 5, 6))
                       for i, s in enumerate(["lobby", "waiting", "playing", "away"] * 4)]
        self.rooms = [dict(room=i, game="rummy" if i % 2 else "dice", names=["WWWWWWWWWWWW"] * 6, playing=False, open=i < 4, mine=i == 0, watch=i % 3 == 1, pro=i % 3 == 0) for i in range(20)]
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
phone.overlay = None; phone.go_holdem(); go()
t = phone.scene = mobile.HoldemTable(phone, ["A", "B", "C"], 500, 5, level="medium")
for _ in range(20000):
    go()
    if t.mode == "over": break
    if t.mine: t.think()
    elif t.steps: t.steps[0][1]()
assert t.game.winners
for phone.overlay in ("menu", "scoring", "pad"): go()
phone.overlay = None; phone.go_spades(); go()
t = phone.scene = mobile.SpadesTable(phone, ["A", "B", "C", "D"], 100, "hard", True)
for _ in range(40000):
    go()
    if t.mode == "over" and t.game.winners: break
    elif t.mode == "over": t.next_hand()
    elif t.mine: t.think()
assert t.game.winners
for phone.overlay in ("menu", "scoring", "pad", "emojis"): go()
phone.settings.token = "t"; phone.overlay = None; phone.go_lobby("why"); go(); phone.settings.server = "x y"; phone.scene.connect(); go(3 and ""); go(); phone.close()
"""
    env = {**__import__("os").environ, "PYTHONPATH": f"{ROOT / 'android/app/src/main/python'}{__import__('os').pathsep}{ROOT}"}
    done = subprocess.run([sys.executable, "-c", code, str(tmp_path)], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
