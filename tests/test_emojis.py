"""Animated emojis: the folders they come from, on their way to a device, in the chat and over the table."""
import io
import random
import wave
from collections import deque

import pygame
import pytest

from tests.test_mobile import Touch
from tests.test_net import enter, place, tick, until, world  # noqa: F401
from tests.test_server import CODE, Clock, Guest
from tenthousand import emojis as E
from tenthousand import app as A
from tenthousand import server as S


def make(folder, name="Happy Ace", size=32, across=4, down=3, notes="Frames: 11\nFrame size: 32 x 32. Frame duration: 100 ms", noise=False, sound=True):
    path = folder / name
    path.mkdir(parents=True, exist_ok=True)
    sheet = pygame.Surface((size * across, size * down), pygame.SRCALPHA)
    rng = random.Random(1)
    for i in range(across * down):
        sheet.fill((20 * i, 255 - 20 * i, 100, 255), (i % across * size, i // across * size, size, size))
    if noise:
        for x in range(size * across):
            for y in range(size * down):
                sheet.set_at((x, y), rng.randbytes(4))
    pygame.image.save(sheet, str(path / "ace_sheet.png"))
    if sound:
        data = io.BytesIO()
        with wave.open(data, "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", ""))
            w.writeframes(b"\0" * 16000)
        (path / "ace.wav").write_bytes(data.getvalue())
    if notes:
        (path / "README.txt").write_text(notes)
    return folder


@pytest.fixture
def still():
    return S.Server(CODE, Clock(), random.Random(5))


def able(server, name, *can):
    guest = Guest(server, name)
    guest.person.can = {"hall", *can}
    return guest


def test_a_folder(tmp_path):
    f = E.Folder(make(tmp_path))
    about = f.all["happy-ace"]
    assert (about.name, about.size, about.frames, about.ms) == ("Happy Ace", 32, 11, 100) and about.sound > 16000
    assert not f.look()
    make(tmp_path, "King - Laughing", size=256, across=2, down=1, notes="", sound=False)
    assert f.look() and f.all["king-laughing"][:1] == ("King - Laughing",) and f.all["king-laughing"][2:5] == (256, 2, 100)
    assert f.all["king-laughing"].sound == 0
    assert E.Folder(tmp_path / "none").all == {} and E.Folder().all == {}


@pytest.mark.parametrize("wrong", ({"size": 30}, {"notes": "Frames: 13\nFrame size: 32 x 32"}, {"name": "!!!"},
                                   {"notes": "Frame size: 32 x 32. Frame duration: 1900 ms"}))
def test_what_cannot_be_used_is_left_out(tmp_path, wrong):
    make(tmp_path)
    make(tmp_path, **{"name": "Bad", **wrong})
    (tmp_path / "Empty").mkdir()
    assert list(E.Folder(tmp_path).all) == ["happy-ace"]


def test_what_others_send():
    good = ["Ace", "0" * 16, 32, 4, 100, 50, 0]
    assert list(E.read_all({"a": good, "../x": good, "b": good[:3], "c": ["A", "x", 32, 4, 100, 50, 0], "d": [*good[:4], 9000, 50, 0],
                            "e": [*good[:5], 10 ** 9, 0], "f": 5})) == ["a"]


def test_the_server_hands_them_out(still, tmp_path):
    still.emojis = E.Folder(make(tmp_path))
    ann, old = able(still, "Ann", "emojis"), able(still, "Old")
    for guest in (ann, old):
        still.emojis.tell(guest.person)
    assert list(ann.last("emojis")["all"]) == ["happy-ace"] and not any(m["t"] == "emojis" for m in old.got)
    for wrong in ({"id": "x"}, {"id": ["happy-ace"]}, {"kind": "name"}, {"at": -1}, {"at": "0"}, {"at": 10 ** 9}):
        ann.say(t="emoji", **{"id": "happy-ace", "kind": "sheet", "at": 0, **wrong})
    assert not any(m["t"] == "emoji" for m in ann.got)
    ann.say(t="emoji", id="happy-ace", kind="sheet", at=0)
    assert ann.last("emoji")["digest"] == still.emojis.all["happy-ace"].digest


def test_from_the_server_to_the_chat(world, place, tmp_path):  # noqa: F811
    make(tmp_path / "em", size=300, across=2, down=1, notes="Frame size: 300 x 300. Frame duration: 500 ms", noise=True)
    place.server.emojis = E.Folder(tmp_path / "em")
    assert place.server.emojis.all["happy-ace"].sheet > 2 * E.PART, "more than two parts"
    a, b = world(), world()
    for x, name in ((a, "Ann"), (b, "Bo")):
        enter(x, place, name)
    until(lambda: a.ui.emotes and b.ui.emotes, a, b)
    a.ui.emotes.to = "hall"
    a.ui.emotes.send("happy-ace")
    until(lambda: "Ann" in a.ui.emotes.now and "Ann" in b.ui.emotes.now, a, b)
    assert b.line.hall_chat[-1] == ("Ann", ":Happy Ace:"), "and that is what older versions show"
    a.ui.emotes.send("happy-ace")                           # not while it plays
    until(lambda: not a.ui.emotes.now and not b.ui.emotes.now, a, b)
    assert len(b.line.hall_chat) == 1
    # It is kept, and it goes when the server takes it away
    again = E.Emojis(a.ui.emotes.emojis.kept)
    assert list(again.all) == ["happy-ace"] and again.find(":Happy Ace:") == "happy-ace" and not again.find("Happy Ace") and not again.find("::")
    (tmp_path / "em" / "Happy Ace" / "ace_sheet.png").unlink()
    place.loop.call_soon_threadsafe(place.server.check_skins)
    until(lambda: not a.ui.emotes, a, b)


def test_damaged_on_the_way(tmp_path):
    class Line:
        emojis, can = {"x": E.About("X", "0" * 16, 32, 1, 100, 4, 0)}, ["emojis"]

        def __init__(self):
            self.parts, self.said = deque(), []

        def say(self, **msg):
            self.said.append(msg)
    line, mine = Line(), E.Emojis(tmp_path)
    mine.keep_up(line)
    line.parts.append({"id": "x", "kind": "sheet", "at": 0, "digest": "0" * 16, "data": "QUJDRA=="})
    for _ in range(5):
        mine.keep_up(line)
    assert len(line.said) == 1 and not mine.all, "not asked for again and again"


@pytest.fixture
def app(world, tmp_path):  # noqa: F811
    a = world()
    a.ui.emotes.emojis = E.Emojis(tmp_path / "kept", E.Folder(make(tmp_path / "own")))
    return a


@pytest.mark.parametrize("go", ("go_rummy", "go_holdem", "go_domino", "go_spades", None))
def test_at_every_table(app, go):
    if go:
        getattr(app, go)()
        app.scene.start(app.scene.players)
    else:
        app.go_table()
    app.intro = None
    x, y, w, h = app.scene.EMOJI
    tick(app)
    tick(app, click=(x + w / 2, y + h / 2))
    assert app.overlay == "emojis"
    tick(app, click=(950 + 60, 250 + 100))
    assert app.overlay is None and [now[2] for now in app.ui.emotes.now.values()] == [True]
    for _ in range(30):
        tick(app, dt=.05)
    assert not app.ui.emotes.now
    tick(app, click=(x + w / 2, y + h / 2))
    tick(app, keys=[pygame.K_ESCAPE])
    assert app.overlay is None
    for p in range(len(getattr(app.scene.game, "names", ()))):
        ex, ey = app.scene.emote_at(p)
        assert 0 < ex < 1280 and 0 < ey < 800


def test_without_emojis_there_is_no_button(world):  # noqa: F811
    app = world()
    app.ui.emotes.emojis = E.Emojis(app.ui.emotes.emojis.kept / "none")
    app.go_spades()
    app.scene.start(app.scene.players)
    app.intro = None
    tick(app, click=(1241, 763))
    assert app.emoji_room == 0 and app.overlay == "menu"


def test_in_a_game_online(world, place, tmp_path):  # noqa: F811
    place.server.emojis = E.Folder(make(tmp_path / "em"))
    a, b = world(), world()
    for x, name in ((a, "Ann"), (b, "Bo")):
        enter(x, place, name)
    until(lambda: a.ui.emotes and b.ui.emotes, a, b)
    a.line.say(t="create", rules={"target": 300, "level": "easy"}, game="rummy")
    until(lambda: a.line.room is not None and b.line.rooms and a.ui.emotes and b.ui.emotes, a, b)
    b.line.say(t="join", room=b.line.rooms[0]["room"])
    until(lambda: len(a.line.players) == 2, a, b)
    a.line.say(t="start")
    until(lambda: isinstance(a.scene, A.RummyTable) and isinstance(b.scene, A.RummyTable), a, b)
    a.intro = b.intro = None
    b.ui.emotes.to = "table"
    b.ui.emotes.send("happy-ace")
    until(lambda: all(x.ui.emotes.now.get("Bo", [0, 0, 0])[2] for x in (a, b)), a, b)
    assert not a.line.hall_chat


def test_the_phone_shows_the_name(place, tmp_path):  # noqa: F811
    place.server.emojis = E.Folder(make(tmp_path / "em"))
    phone = Touch().phone
    enter(phone, place, "Ann")
    until(lambda: phone.line and phone.line.on, phone)
    phone.line.talk(":Happy Ace:", True)
    until(lambda: phone.line.hall_chat, phone)
    assert phone.line.hall_chat[-1][1] == ":Happy Ace:"
