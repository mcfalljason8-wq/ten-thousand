"""The introduction of the players before a game, and the podium after it."""
import base64
import json
import random

import pygame
import pytest

from tests import test_net as N
from tests.test_app import app, picture, step  # noqa: F401
from tests.test_mobile import Touch, touch  # noqa: F401
from tests.test_net import place, tick, until, world  # noqa: F401
from tenthousand import app as A
from tenthousand import mobile as M
from tenthousand import net, server, show
from tenthousand import rummy_table as T


@pytest.fixture(autouse=True)
def with_show(no_show, monkeypatch):
    monkeypatch.setattr(A.App, "SHOW", True)


@pytest.fixture
def paced(place, monkeypatch):  # noqa: F811
    monkeypatch.setitem(server.PACE, "show", 1.0)       # which place had made short


def people(n):
    return [A.seat("WWWWWWWWWWWW", i % 2 == 1) for i in range(n)]


@pytest.mark.parametrize("n", [2, 3, 6])
def test_introduced_before_a_game(app, n):
    app.settings.players = people(n)
    played = []
    app.sounds.play = lambda name, volume=1: played.append(name)
    app.go_table()
    table, steps = app.scene, 0
    while app.intro:
        step(app)
        steps += 1
        assert table.age == 0, "the table waits"
    assert abs(steps * .05 - net.show_time(n)[1]) < .2
    assert played.count("slam") >= n + 1 and "ring" in played
    step(app)
    assert app.scene is table and table.age > 0


def test_a_press_ends_it_and_does_nothing_else(app):
    app.go_table()
    step(app, 5)
    step(app, keys=[pygame.K_SPACE])
    assert not app.intro and app.scene.step == 0
    app.go_rummy()
    step(app, click=(1100, 746))
    assert isinstance(app.scene, T.RummyTable) and app.intro
    step(app, click=(640, 400))
    assert not app.intro
    app.scene.play_again()
    assert app.intro, "again before the next game"


def test_the_buttons_that_start_a_game(app, touch):
    app.go_setup()
    step(app, keys=[pygame.K_RETURN])
    assert isinstance(app.scene, A.Table) and app.intro
    for go in (touch.phone.go_setup, touch.phone.go_rummy):
        go()
        touch.tap("Start game")
        assert touch.phone.intro
        touch.go(3)
        assert touch.phone.intro, "the tap on the button does not end it"
        touch.go(1, "back")
        assert not touch.phone.intro and "leave" not in touch.platform.log


@pytest.mark.parametrize("game", ["dice", "rummy"])
@pytest.mark.parametrize("n", [2, 3, 4, 5, 6])
def test_on_a_phone_all_of_it_fits(touch, game, n):
    phone = touch.phone
    for touch.size in ((1080, 2340), (720, 1280), (1600, 2000)):
        if game == "dice":
            phone.settings.players = people(n)
            phone.go_table()
        else:
            phone.scene = M.RummyTable(phone, ["WWWWWWWWWWWW"] * n, 500, random.Random(1))
            phone.introduce()
        while phone.intro:
            touch.go()
            calm = phone.intro and phone.intro.jolt < .5 and phone.intro.t > phone.intro.met + 1.5
            if calm:
                inside(touch)
        assert "\tcards" not in touch.out
        phone.scene.mode = "over"
        if game == "dice":
            for k, p in enumerate(phone.scene.game.players):
                p.total = 10_000 - 50 * k
            phone.scene.finish()
        else:
            phone.scene.game.totals[:] = [-1000 - k for k in range(n)]
            phone.scene.game.rounds = [[(1, 2, -1)] * n]
            phone.scene.game.champion = 1
        assert not phone.scene.podium.done
        while not phone.scene.podium.done or phone.scene.podium.jolt > .5:
            touch.go()
        inside(touch)
        assert {"Play again", "1st", "2nd"} <= set(touch.labels())


def inside(touch):
    for line in touch.out.split("\n"):
        kind, *a = line.split("\t")
        if kind == "T":
            x, y, size, anchor = float(a[0]), float(a[1]), float(a[3]), int(a[5])
            w = touch.platform.width(a[6], a[2]) * size / 100
            left = x - w * anchor / 2
            assert left > -1 and left + w < touch.size[0] + 1 and 60 <= y <= touch.size[1] - 40, a[6]
        elif kind == "I":
            x, y, w, scale = map(float, a[:4])
            assert y - w * scale * .7 > 60 and y + w * scale * .7 < touch.size[1], line


def test_places():
    e = [show.Entry(n, "", "dice", "", ()) for n in "ABCDE"]
    assert [(p.name, p.place) for p in show.ranked(e, [50, 90, 70, 70, 10])] == [("B", 1), ("C", 2), ("D", 2), ("A", 4), ("E", 5)]
    assert [(p.name, p.place) for p in show.ranked(e[:3], [90, 90, 10])] == [("A", 1), ("B", 1), ("C", 3)]


def test_podium_of_rummy(app):
    """Skipped at once with a key; the last round can still be read; the winner of sudden death is first."""
    t = app.scene = T.RummyTable(app, ["Me", "Ruby", "Jack"], 500, random.Random(1), "hard")
    t.game.rounds, t.game.totals, t.game.champion, t.mode = [[(5, 0, 5)] * 3], [520, 520, 100], 1, "over"
    assert [(p.name, p.place) for p in t.podium.players] == [("Ruby", 1), ("You", 2), ("Jack", 3)]
    assert t.podium.title == "Ruby wins!" and t.podium.players[0].note == "hard computer"
    step(app, 3)
    step(app, keys=[pygame.K_RETURN])
    assert app.scene is t and t.podium.done
    step(app, click=(330, 750))
    assert t.details and t.podium is None
    step(app, 2)
    step(app, keys=[pygame.K_RETURN])
    assert app.scene is not t and app.intro


def test_online(world, place, paced):
    """Everyone sees it; computers wait for it, but not longer than for the last who watches."""
    a, b = N.connect(world, place, computers=1)
    a.scene.wire.say(t="start")
    until(lambda: a.intro and b.intro, a, b)
    room = place.room
    assert room.ready - room.clock() > 5 and [p.name for p in a.intro.players] == ["Ann", "Bo", "Computer"]
    tick(a, keys=[pygame.K_SPACE])
    until(lambda: len(room.watching) == 1, a, b)
    assert not a.intro and b.intro and room.ready - room.clock() > 4
    tick(b, click=(100, 100))
    until(lambda: room.ready - room.clock() < 2, a, b)
    N.throw_all([a, b])
    # Whoever comes back into it does not see that again
    b.scene.wire.leave()
    b.scene = A.Lobby(b)
    until(lambda: b.scene.where == "hall" and b.scene.wire.rooms, a, b)
    b.scene.wire.join(room.id)
    until(lambda: isinstance(b.scene, A.Table), a, b)
    assert not b.intro


def test_online_rummy_and_the_end_of_it(world, place, paced):
    a, b = rummy(world, place)
    a.scene.wire.say(t="start")
    until(lambda: a.intro and b.intro, a, b)
    match = place.room.match
    assert match.ready - match.clock() > 7 and a.intro.players[0].kind == "cards"
    tick(a, keys=[pygame.K_SPACE])
    a.scene.end_for_all()                   # in the middle of the other one's show
    until(lambda: isinstance(b.scene, A.Lobby) and b.scene.where == "room", a, b, seconds=12)
    assert not b.intro


def rummy(world, place):
    a, b = N.connect(world, place)
    a.scene.wire.leave(), b.scene.wire.leave()
    until(lambda: a.scene.where == b.scene.where == "hall", a, b)
    a.settings.game = "rummy"
    a.scene.new_game()
    until(lambda: a.scene.where == "room" and b.scene.wire.rooms, a, b)
    b.scene.wire.join(b.scene.wire.rooms[0]["room"])
    until(lambda: b.scene.where == "room" and len(a.scene.wire.players) == 2, a, b)
    return a, b


def test_large_pictures(world, place, tmp_path, monkeypatch):
    """Everyone at the table gets the large one of those who play; a bad one changes nothing."""
    folder = tmp_path / "skins"
    folder.mkdir()
    (folder / "star.png").write_bytes(picture())
    (folder / "large.png").write_bytes(picture(600, 400))
    (folder / "huge.png").write_bytes(picture(64, 1700))
    star = {"name": "Star", "picture": "star.png", "large": "large.png", "for": ["Ann"]}
    (folder / "skins.json").write_text(json.dumps({"star": star}))
    place.server.skins = server.Skins(folder)
    (folder / "skins.json").write_text(json.dumps({"star": {**star, "large": "huge.png"}, "more": star}))
    place.server.skins.seen = None
    assert not place.server.skins.look() and list(place.server.skins.large) == ["star"]
    monkeypatch.setattr(A, "settings_path", lambda: tmp_path / "data" / "settings.json")
    a, b = N.connect(world, place)
    until(lambda: all(x.ui.skins.get("star") and x.ui.skins.big("star") is not x.ui.skins.get("star") for x in (a, b)), a, b)
    assert b.ui.skins.big("star").get_size() == (600, 400) and b.ui.skins.get("star").get_size() == (64, 64)
    assert a.ui.skins.big("") is None and a.ui.skins.big("none") is None
    a.settings.save()
    assert A.Settings().large == {"star": net.read_large(picture(600, 400))}
    a.scene.wire.say(t="start")
    until(lambda: a.intro and b.intro, a, b)
    for _ in range(140):                    # drawn from beginning to end
        a.intro and a.intro.draw(.05)


def test_sizes_of_pictures():
    webp = base64.b64decode("UklGRiQAAABXRUJQVlA4IBgAAAAwAQCdASoBAAEAAwA0JaQAA3AA/vuUAAA=")
    lossless = b"RIFF\x1a\0\0\0WEBPVP8L\x0d\0\0\0\x2f" + (799 | 399 << 14).to_bytes(4, "little") + bytes(8)
    extended = b"RIFF\x1a\0\0\0WEBPVP8X\x0a\0\0\0\x10\0\0\0" + (1199).to_bytes(3, "little") + (789).to_bytes(3, "little")
    assert net.size_of(webp) == (1, 1) and net.size_of(lossless) == (800, 400) and net.size_of(extended) == (1200, 790)
    assert net.size_of(picture(100, 64)) == (100, 64) and net.size_of(b"GIF89a") is None
    assert net.read_large(extended) and not net.read_large(webp) and not net.read_large(extended + bytes(700_000))


@pytest.mark.parametrize("phone", (False, True))
def test_an_avatar_made_for_someone(world, place, tmp_path, monkeypatch, phone):  # noqa: F811
    """It is revealed once, together with their emoji, and then shown around every game instead of what they play with."""
    from tenthousand import emojis as E
    from tests.test_emojis import SIZES, make
    folder = tmp_path / "skins"
    folder.mkdir()
    (folder / "ann.png").write_bytes(picture())
    (folder / "plain.png").write_bytes(picture(70, 70))
    (folder / "large.png").write_bytes(picture(600, 600))
    (folder / "avatars.json").write_text(json.dumps({"ann": {"picture": "ann.png", "large": "large.png", "for": ["Ann"]},
                                                     "plain": {"picture": "plain.png", "for": ["Bo"]}}))
    place.server.skins = server.Skins(folder)
    touch = Touch() if phone else None
    made = []

    def app():
        made.append(1)
        return touch.phone if phone and len(made) == 1 else world()
    a, b = N.connect(None, place, make=app)
    place.server.emojis = E.Folder(make(tmp_path / "em", name="Her Own", notes=SIZES + "Only for: Ann\nReveal: Your signature emoji and avatar!"))
    for p in place.server.people:           # she is here already when it is added
        place.server.emojis.tell(p, place.server.gifts)
    until(lambda: a.overlay == "gift", a, b)
    assert a.gift.kind == "own" and a.gift.avatar == "ann" and a.gift.when == "Your signature emoji and avatar!"
    for _ in range(50):
        tick(a, b, dt=.05)
    assert a.overlay == "gift" and not b.overlay
    w, h, wide = a.gift.page
    tick(a, click=(w / 2, h / 2))
    tick(a, click=(500, 740) if wide else (200, h - 80))
    assert not a.overlay
    until(lambda: place.server.gifts.told == {"ann": ["her-own"]}, a, b)
    until(lambda: b.ui.skins.big("ann") is not b.ui.skins.get("ann"), a, b)
    a.scene.wire.say(t="start")
    until(lambda: a.intro and b.intro, a, b)
    for x in (a, b):
        assert [(p.kind, p.skin) for p in x.intro.players] == [("face", "ann"), ("dice", "")], "his has no large one"
    for _ in range(140):
        for x in (a, b):
            x.intro and x.intro.draw(.05)
    podium = show.Podium(b, [show.Entry("Ann", "", "cards", "", (), "5", 1), show.Entry("Bo", "", "cards", "", (), "3", 2)], "Ann wins!")
    assert podium.cards and podium.players[0].kind == "face"
    for _ in range(100):
        podium.draw(.05)
