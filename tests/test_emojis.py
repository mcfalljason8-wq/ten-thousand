"""Animated emojis: the folders they come from, on their way to a device, in the chat and over the table."""
import io
import json
import random
import wave
from collections import deque
from datetime import date

import pygame
import pytest

from tests.test_mobile import Touch
from tests.test_net import enter, place, tick, until, world  # noqa: F401
from tests.test_server import CODE, Clock, Guest
from tenthousand import emojis as E
from tenthousand import app as A
from tenthousand import server as S
from tenthousand.gifts import Gifts
from tenthousand.purses import Purses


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
    return Guest(server, name, ["hall", *can])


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
        still.emojis.tell(guest.person, still.gifts)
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
        gifts = None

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
    until(lambda: not app.ui.emotes.now, app)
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


# ---- those that are only given out on some days ---------------------------------------------
NOTES = "Limited edition unlock: January 1, 2027.\nFrames: 11\nFrame size: 32 x 32. Frame duration: 100 ms"
DAY = date(2027, 1, 1)


def limited(tmp_path, notes=NOTES, name="Queen - 2027"):
    make(tmp_path, notes=notes, name=name)
    return E.Folder(make(tmp_path))


def given(server, tmp_path, today=DAY):
    server.emojis, server.gifts = limited(tmp_path / "em"), Gifts(tmp_path / "gifts.json", lambda: today)


@pytest.mark.parametrize("line,days", (("Limited edition unlock: January 1, 2027.", (DAY, DAY)), ("limited: 2027-01-01", (DAY, DAY)),
                                       ("Frames: 11\nLimited: December 24, 2026 to January 1, 2027", (date(2026, 12, 24), DAY)),
                                       ("This is not limited in any way", None), ("", None)))
def test_the_days_are_in_its_notes(tmp_path, line, days):
    f = limited(tmp_path, line + "\nFrame size: 32 x 32")
    assert f.limited == ({"queen-2027": days} if days else {}) and len(f.all) == 2


@pytest.mark.parametrize("line", ("Limited: soon", "Limited: Jan 1, 2027", "Limited: January 32, 2027", "Limited: 2027-01-02 to 2027-01-01"))
def test_a_wrong_day_does_not_make_it_free_for_all(tmp_path, line):
    assert list(limited(tmp_path, line + "\nFrame size: 32 x 32").all) == ["happy-ace"]


def test_only_on_that_day_and_for_good(still, tmp_path):
    given(still, tmp_path)
    ann = able(still, "Ann", "emojis", "gifts")
    still.give_today()
    still.give_today()
    assert ann.last("gifts") == {"t": "gifts", "locked": [], "news": [["queen-2027", "January 1, 2027"]], "awards": [], "deeds": []}
    assert sum(m["t"] == "gifts" for m in ann.got) == 1
    still.gifts.today = lambda: date(2027, 1, 2)
    bo = able(still, "Bo", "emojis", "gifts")
    still.give_today()
    still.emojis.tell(bo.person, still.gifts)
    assert bo.last("gifts")["locked"] == ["queen-2027"] and not bo.last("gifts")["news"] and "queen-2027" in bo.last("emojis")["all"]
    # Only Ann can send it
    for kind in ("hall", "chat"):
        bo.say(t=kind, text=" :Queen - 2027: ")
        assert "not one of yours" in bo.last("note")["why"] and not any(m["t"] == "says" for m in ann.got)
    ann.say(t="hall", text=":Queen - 2027:")
    assert bo.last("says")["line"] == ["Ann", ":Queen - 2027:"]
    bo.say(t="hall", text=":Happy Ace:")
    assert ann.last("says")["line"][0] == "Bo"
    # It is kept, and shown once
    for wrong in (["queen-2027"], "x", None):
        ann.say(t="shown", emoji=wrong)
    assert Gifts(tmp_path / "gifts.json").news("ann", still.emojis.limited) == ["queen-2027"]
    bo.say(t="shown", emoji="queen-2027")
    ann.say(t="shown", emoji="queen-2027")
    again = Gifts(tmp_path / "gifts.json")
    assert again.got == {"queen-2027": {"ann": "2027-01-01"}} and again.told == {"ann": ["queen-2027"]} and not again.news("ann", still.emojis.limited)


def test_only_for_some_accounts(still, tmp_path):
    make(tmp_path, name="Signature")
    (tmp_path / "Signature" / "Only for.txt").write_text("Only for: ANN, Bo.")
    still.emojis = E.Folder(make(tmp_path))
    assert still.emojis.only == {"signature": {"ann", "bo"}}
    ann, cy, older = (able(still, name, *can) for name, can in (("Ann", ("emojis", "gifts")), ("Cy", ("emojis", "gifts")), ("Di", ("emojis",))))
    assert ann.last("gifts")["locked"] == [] and ann.last("gifts")["news"] == []
    assert cy.last("gifts")["locked"] == ["signature"] and "signature" in cy.last("emojis")["all"]
    assert list(older.last("emojis")["all"]) == ["happy-ace"]
    cy.say(t="hall", text=":Signature:")
    assert "not one of yours" in cy.last("note")["why"] and not any(m["t"] == "says" for m in ann.got)
    ann.say(t="hall", text=":Signature:")
    assert cy.last("says")["line"] == ["Ann", ":Signature:"]
    (tmp_path / "Signature" / "Only for.txt").write_text("Only for: Cy")
    still.check_skins()
    assert ann.last("gifts")["locked"] == ["signature"] and cy.last("gifts")["locked"] == []
    (tmp_path / "Signature" / "Only for.txt").write_text("Only for:")
    assert still.emojis.look() and list(still.emojis.all) == ["happy-ace"], "rather nobody than everybody"


def test_older_versions_get_it_as_well(still, tmp_path):
    given(still, tmp_path)
    released, test_copy = able(still, "Ann"), able(still, "Bo", "emojis")
    still.give_today()
    assert "Queen - 2027" in released.last("note")["why"] and not any(m["t"] == "gifts" for m in released.got + test_copy.got)
    assert "queen-2027" in test_copy.last("emojis")["all"]
    still.gifts.today = lambda: date(2027, 1, 2)
    late = able(still, "Cy", "emojis")
    still.emojis.tell(late.person, still.gifts)
    assert list(late.last("emojis")["all"]) == ["happy-ace"], "these would offer whatever they know"


def test_who_was_here_before_the_server_knew(tmp_path):
    """The purses know who was here last on which day."""
    purses = Purses(today=lambda: DAY)
    purses.come("ann", "Ann")
    purses.today = lambda: date(2027, 1, 2)
    purses.come("bo", "Bo")
    limited(tmp_path / "em")
    server = S.Server(CODE, purses=purses, emojis=tmp_path / "em", gifts=Gifts(tmp_path / "gifts.json", purses.today))
    assert server.gifts.got == {"queen-2027": {"ann": "2027-01-01"}}


@pytest.mark.parametrize("phone", (False, True))
def test_the_show_about_it(world, place, tmp_path, phone):  # noqa: F811
    given(place.server, tmp_path)
    touch = Touch() if phone else None
    a, b = touch.phone if phone else world(), world()
    enter(a, place, "Ann")
    until(lambda: a.overlay == "gift", a)
    assert a.gift.when == "January 1, 2027"
    place.server.gifts.today = lambda: date(2027, 1, 2)
    enter(b, place, "Bo")
    until(lambda: len(b.ui.emotes.emojis.all) == 2, a, b)
    for _ in range(40):
        tick(a, dt=.05)
    w, h, wide = a.gift.page
    tick(a, click=(w / 2, h / 2))                           # enough of it
    assert a.overlay == "gift" and a.gift.t >= a.gift.end
    tick(a, click=(790, 740) if wide else (560, h - 80))    # but once more
    assert a.gift.t < a.gift.end
    tick(a, click=(w / 2, h / 2))
    tick(a, click=(500, 740) if wide else (200, h - 80))
    assert a.overlay is None and a.gift is None
    until(lambda: place.server.gifts.told == {"ann": ["queen-2027"]}, a, b)
    for _ in range(5):
        tick(a)
        tick(b)
    assert a.overlay is None and b.overlay is None and not b.ui.emotes.emojis.news
    assert a.ui.emotes.emojis.mine == ["happy-ace", "queen-2027"] and b.ui.emotes.emojis.mine == ["happy-ace"]
    assert E.Emojis(b.ui.emotes.emojis.kept).mine == ["happy-ace"], "also without a connection"
    a.ui.emotes.to = "hall"
    a.ui.emotes.send("queen-2027")
    until(lambda: "Ann" in b.ui.emotes.now, a, b)
    # Another sign-in does not bring it again
    a.hang_up()
    a.go_home()
    a.go_online()
    until(lambda: a.line and a.line.on and a.line.emojis is None and a.ui.emotes, a, b)
    for _ in range(20):
        tick(a)
    assert a.overlay is None


def test_it_goes_away_during_the_show(world, place, tmp_path):  # noqa: F811
    given(place.server, tmp_path)
    a = world()
    enter(a, place, "Ann")
    until(lambda: a.overlay == "gift", a)
    a.ui.emotes.emojis.sent.pop("queen-2027")
    a.ui.emotes.emojis.ready = None
    tick(a)
    assert a.overlay is None


def test_a_damaged_list(tmp_path):
    (tmp_path / "gifts.json").write_text(json.dumps({"got": []}))
    with pytest.raises((KeyError, AttributeError)):
        Gifts(tmp_path / "gifts.json")


def test_the_picture_keeps_up_with_the_sound(monkeypatch):
    """A frame that takes long must not leave the pictures behind."""
    from types import SimpleNamespace as Some

    from tenthousand import emotes
    now = [100.0]
    monkeypatch.setattr(emotes.time, "monotonic", lambda: now[0])
    about = E.About("Happy", "0" * 16, 64, 20, 60, 1, 0)
    app = Some(ui=None, scene=Some(wire=None), line=None)
    playing = emotes.Emotes(app, Some(all={"happy": about}))
    playing.frames[about.digest], playing.ring = ["picture"], lambda key: None
    playing.play("Ann", "happy", True)
    now[0] += .5
    playing.update(.05)                     # dt is never more than that
    assert playing.at(about, playing.now["Ann"][1]) == 8
    now[0] += .8
    playing.update(.05)
    assert not playing.now


# ---- those that are earned, or made for someone -------------------------------------------------
SIZES = "Frames: 11\nFrame size: 32 x 32. Frame duration: 100 ms\n"
ROYAL = [9, 10, 11, 12, 0]                                      # 10, J, Q, K and A of the first suit


@pytest.fixture
def special(tmp_path):
    """A folder with one for a royal flush and one for Ann alone."""
    make(tmp_path / "em", name="Legend", notes=SIZES + "Earned by: Royal Flush.")
    make(tmp_path / "em", name="Her Own", notes=SIZES + "Only for: Ann\nReveal: Your signature emoji and avatar are here!")
    return E.Folder(make(tmp_path / "em"))


def test_notes_about_who_gets_it(tmp_path, special, caplog):
    assert special.earned == {"legend": "royal flush"} and special.only == {"her-own": {"ann"}}
    assert special.reveal == {"her-own": "Your signature emoji and avatar are here!"}
    make(tmp_path / "em", name="Wrong", notes=SIZES + "Earned by: luck")
    assert special.look() is False and "wrong" not in special.all and "luck" in caplog.text, "not for everybody by mistake"


def test_earned_once_and_for_good(still, tmp_path, special):
    still.emojis, still.gifts = special, Gifts(tmp_path / "gifts.json", lambda: DAY)
    can = "emojis", "gifts", "earn"
    ann, bo, old = able(still, "Ann", *can), able(still, "Bo", *can), able(still, "Old", "emojis", "gifts")
    still.emojis.tell(bo.person, still.gifts)
    assert bo.last("gifts")["locked"] == ["her-own", "legend"] and not bo.last("gifts")["awards"]
    assert ann.last("gifts")["awards"] == [["her-own", "own", "Your signature emoji and avatar are here!"]]
    bo.say(t="hall", text=":Legend:")
    assert "not one of yours" in bo.last("note")["why"]
    bo.say(t="earn", what="nothing")
    bo.say(t="earn", what=["royal flush"])
    assert not still.gifts.got
    bo.say(t="earn", what="royal flush")
    assert "You earned an emoji: Legend!" == bo.last("note")["why"]
    told = bo.last("gifts")
    assert told["locked"] == ["her-own"] and told["deeds"] == ["royal flush"]
    assert told["awards"] == [["legend", "earned", "You scored a royal flush in Texas Hold ’Em."]]
    count = len(bo.got)
    bo.say(t="earn", what="royal flush")
    assert [m["t"] for m in bo.read().got[count:]] == ["gifts", "emojis"], "said again, as the answer may have been lost"
    bo.say(t="shown", emoji="her-own")
    bo.say(t="shown", emoji="happy-ace")
    assert not still.gifts.told
    bo.say(t="shown", emoji="legend")
    ann.say(t="shown", emoji="her-own")
    again = Gifts(tmp_path / "gifts.json")
    assert again.told == {"bo": ["legend"], "ann": ["her-own"]} and again.has("bo", "royal flush")
    for who in (ann, bo):
        still.emojis.tell(who.person, again)
        assert not who.last("gifts")["awards"]
    still.emojis.tell(old.person, again)
    old.say(t="earn", what="royal flush")
    assert "Update the game" in old.last("note")["why"] and "legend" not in old.last("gifts")["locked"]


def test_who_has_a_royal_flush():
    from tenthousand import holdem as H
    g = H.Holdem(["Ann", "Bo", "Cy"], 500)
    g.deal()
    g.hands, g.board = [ROYAL[:2], [20, 21], [30, 31]], [*ROYAL[2:], 40, 41]
    assert g.royals == [0]
    g.board = ROYAL[2:]
    assert g.royals == [0], "also if the others have given up before the last card"
    g.folded.add(0) if isinstance(g.folded, set) else g.folded.append(0)
    assert g.royals == []
    g.board = ROYAL
    assert g.royals == [1, 2], "all of it on the table"
    g.hands[1] = [60, 61]
    assert g.royals == [2], "cards nobody has shown us"
    g.board = []
    assert g.royals == []


def test_a_royal_flush_in_a_room(still, special):
    from tenthousand import holdem as H
    still.emojis = special
    ann, bo = able(still, "Ann", "emojis", "gifts", "earn"), able(still, "Bo", "emojis", "gifts", "earn")
    for g in (ann, bo):
        g.person.games.add("holdem")
    ann.say(t="create", game="holdem", rules={})
    room = ann.person.room
    bo.say(t="join", room=room.id)
    ann.say(t="start")
    game = room.match.game
    game.hands[:] = [[20, 34], ROYAL[:2]]
    game.deck[:] = [c for c in game.deck if c not in ROYAL] + [40, 41]
    game.board[:] = ROYAL[2:]
    game.phase = H.FLOP
    for _ in range(40):
        if game.phase == H.OVER:
            break
        if game.current is None:
            still.clock.now += 9
            room.tick()
            continue
        who = (ann, bo)[game.current]
        who.say(t="want", g=room.game_no, do="call" if game.to_call else "check", n=room.match.step)
    assert game.phase == H.OVER
    assert set(still.gifts.got["royal flush"]) == {"bo"} and "Legend" in bo.last("note")["why"]


@pytest.mark.parametrize("phone", (False, True))
def test_a_royal_flush_alone(world, place, tmp_path, special, phone):  # noqa: F811
    """Even without a connection: the server hears of it later."""
    place.server.emojis = special
    touch = Touch() if phone else None
    a = touch.phone if phone else world()
    enter(a, place, "Bo")
    until(lambda: a.line and a.line.on and len(a.ui.emotes.emojis.all) == 3, a)
    line, a.line = a.line, None
    a.go_holdem()
    a.scene.start(a.scene.players)
    a.intro = None
    game = a.scene.game
    me = a.scene.ME
    game.hands[me], game.board = ROYAL[:2], [*ROYAL[2:], 40, 41]
    a.scene.score()
    a.scene.score()
    assert a.settings.deeds == [["Bo", "royal flush"]] and A.Settings().deeds == a.settings.deeds
    a.go_home()
    a.line = line
    until(lambda: a.overlay == "gift", a)
    assert a.gift.kind == "earned" and not a.gift.avatar
    until(lambda: a.settings.deeds == [], a)
    for _ in range(40):
        tick(a, dt=.05)
