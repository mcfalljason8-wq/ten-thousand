"""Sets of pictures that are won by beating the computer: who gets them, when they are shown, and wearing them."""
import json
import random
from datetime import date

import pygame
import pytest

from tenthousand import app as A
from tenthousand import domino as D
from tenthousand import holdem as H
from tenthousand import server as S
from tenthousand.net import PARTS, SETS
from tenthousand.rewards import Rewards
from tenthousand.wins import Wins
from tests.test_app import picture
from tests.test_mobile import Touch
from tests.test_net import enter, place, tick, until, world  # noqa: F401
from tests.test_server import CODE, Clock, Guest, full


def folder_with(path, sets):
    path.mkdir(exist_ok=True)
    for n, use in enumerate(PARTS):
        (path / f"{use}.png").write_bytes(picture(100, 140) if use == "cards" else picture(64, 128) if use == "bone" else picture(64 + n, 64 + n))
    games = {}
    for s in sets:
        game, level = SETS[s]
        games.setdefault(game, {})[level] = {use: f"{use}.png" for use in PARTS if use != "bone" or game == "domino"}
    (path / "rewards.json").write_text(json.dumps(games))
    return path


def test_who_has_won_what(tmp_path):
    file = tmp_path / "wins.json"
    wins = Wins(file, lambda: date(2027, 1, 2))
    assert wins.add("ann", "rummy", "hard") == "rummy-hard" and wins.add("ann", "rummy", "hard") is None
    assert wins.add("ann", "chess", "hard") is None and wins.add("ann", "rummy", "x") is None
    assert wins.news("ann", []) == [] and wins.news("ann", ["rummy-hard"]) == ["rummy-hard"]
    wins.tell("bo", "rummy-hard")
    wins.tell("ann", "rummy-hard")
    again = Wins(file)
    assert again.of("ann") == ["rummy-hard"] and again.won["rummy-hard"]["ann"] == "2027-01-02" and again.of("bo") == []
    assert again.news("ann", ["rummy-hard"]) == [] and set(again.told) == {"ann"}


@pytest.fixture
def still(tmp_path):
    return S.Server(CODE, Clock(), random.Random(5), skins=folder_with(tmp_path / "skins", ["dice-easy", "rummy-hard", "holdem-easy"]))


def able(server, name):
    guest = Guest(server, name)
    guest.person.can.add("sets")
    server.skins.tell(guest.person)
    return guest


def test_the_server_gives_them_out(still):
    ann, old = able(still, "Ann"), Guest(still, "Old")
    assert ann.last("sets") == {"t": "sets", "there": ["dice-easy", "rummy-hard", "holdem-easy"], "won": [], "news": []}
    assert old.last("sets") is None and old.last("skins")["wear"] == []
    for msg in ({"game": "rummy", "level": "hard"}, {"game": "rummy", "level": "easy"}, {"game": [], "level": None}, {}):
        ann.say(t="beat", **msg)
    assert ann.last("sets")["won"] == ["rummy-easy", "rummy-hard"] and ann.last("sets")["news"] == ["rummy-hard"]
    skins = ann.last("skins")
    assert (skins["wear"], skins["hold"], skins["show"]) == (["rummy-hard-dice"], ["rummy-hard-cards"], ["rummy-hard-face"])
    ann.say(t="look", skin="rummy-hard-dice", back="holdem-easy-cards", face="rummy-hard-face")
    assert (ann.person.skin, ann.person.back, ann.person.face) == ("rummy-hard-dice", "", "rummy-hard-face")
    ann.say(t="shown", set="rummy-hard")
    ann.say(t="shown", set=["x"])
    still.skins.tell(ann.person)
    assert ann.last("sets")["news"] == []
    # An older version only says so for Hold 'Em; it gets the pictures all the same
    old.person.games.add("holdem")
    old.say(t="won", game="holdem", level="easy")
    assert old.last("skins")["hold"] == ["holdem-easy-cards"] and "sets" not in {m["t"] for m in old.got}
    assert any("won new pictures" in m.get("why", "") for m in old.got if m["t"] == "note")


def test_broken_rewards_change_nothing(still, tmp_path):
    file, before = tmp_path / "skins" / "rewards.json", list(still.skins.all)
    assert len(before) == 9
    for wrong in ({"chess": {"easy": {"dice": "dice.png"}}}, {"dice": {"easy": {"dice": "cards.png"}}}, {"dice": {"easy": {"cards": "dice.png"}}},
                  {"dice": {"easy": {"dice": "none.png"}}}, {"domino": {"easy": {"bone": "cards.png"}}}, {"domino": {"easy": {"face": "bone.png"}}}, {"dice": []}, []):
        file.write_text(json.dumps(wrong))
        still.skins.seen = []
        assert not still.skins.look() and list(still.skins.all) == before


def test_pictures_made_after_the_win(still, tmp_path):
    ann = able(still, "Ann")
    ann.say(t="beat", game="rummy", level="easy")
    assert ann.last("sets")["won"] == ["rummy-easy"] and ann.last("sets")["news"] == []
    folder_with(tmp_path / "skins", ["rummy-easy"])
    still.skins.seen = []
    still.check_skins()
    assert ann.last("sets")["news"] == ["rummy-easy"] and ann.last("skins")["hold"] == ["rummy-easy-cards"]


def finish(room, winner, other=0):
    """The game in this room ends, and this seat has won it."""
    if room.game == "dice":
        game = room.match.game
        game.phase = "over"
        for i, p in enumerate(game.players):
            p.total = 10_000 if i == winner else other
        room.settle()
    elif room.game == "holdem":
        room.match.game.stacks, room.match.game.phase = [2000 * (i == winner) for i in range(len(room.seats))], H.OVER
        room.count(True)


def test_winning_in_a_room(still):
    room, (ann, bo) = full(still, "Ann", "Bo", computers=1, rules={"level": "hard"})
    ann.say(t="start")
    finish(room, 1)
    assert still.skins.wins.of("bo") == ["dice-hard"] and still.skins.wins.of("ann") == []
    for computers, winner in ((0, 0), (1, 2)):              # nobody to beat; a computer won
        room, (ann, bo) = full(still, *(f"{n}{computers}" for n in ("Cy", "Di")), computers=computers)
        ann.say(t="start")
        finish(room, winner)
        assert not any(k[:2] in ("cy", "di") for who in still.skins.wins.won.values() for k in who)


def test_whole_games_online_count(still):
    """Real games to the end: whoever wins has the set, if it is a person."""
    seen = set()
    for n in range(12):
        name = f"P{n}"
        room, (guest,) = full(still, name, computers=1, rules={"level": "easy"})
        guest.say(t="start")
        for _ in range(60_000):
            still.clock.now += 5
            room.tick()
            guest.play()
            if room.match.over:
                break
        winners = room.match.game.winners
        me = winners == [room.match.game.players[0]]
        assert (still.skins.wins.of(name.casefold()) == ["dice-easy"]) == me
        seen.add(me)
        if len(seen) == 2:
            return
    raise AssertionError("it should go both ways")


@pytest.fixture
def ready(place, tmp_path, monkeypatch):  # noqa: F811
    place.server.skins = S.Skins(folder_with(tmp_path / "skins", ["dice-easy", "rummy-hard", "holdem-easy"]))
    made = iter(range(9))
    monkeypatch.setattr(A, "settings_path", lambda: tmp_path / "data" / "settings.json")
    return place, made


@pytest.mark.parametrize("phone", [False, True])
def test_winning_and_wearing(world, ready, phone):  # noqa: F811
    place, _ = ready  # noqa: F811
    a = Touch().phone if phone else world()
    a.beat("rummy", "hard")
    assert a.settings.owed == [], "nobody is signed in"
    enter(a, place, "Ann")
    until(lambda: a.line and a.line.on and a.settings.sets, a)
    a.go_home()
    a.beat("rummy", "hard")
    a.beat("rummy", "easy")                                     # there is nothing to see for this one yet
    until(lambda: a.overlay == "prize" and "rummy-easy" in a.settings.won, a)
    assert a.settings.skin == a.settings.back == a.settings.face == "", "it is asked first"
    tick(a, keys=[pygame.K_ESCAPE])                             # hurry it up
    assert a.overlay == "prize"
    tick(a, keys=[pygame.K_RETURN] if not phone else (), click=(200, a.ui.H - 80) if phone else None)
    assert a.overlay is None and (a.settings.skin, a.settings.back, a.settings.face) == tuple(f"rummy-hard-{use}" for use in ("dice", "cards", "face"))
    until(lambda: place.server.find("ann").look[2:] == ["rummy-hard-face", "rummy-hard-cards"], a)
    until(lambda: place.server.skins.wins.told == {"ann": ["rummy-hard"]}, a)
    for _ in range(5):
        tick(a)
    assert a.overlay is None and not a.settings.owed
    # The page with all of them
    a.go_rewards()
    assert isinstance(a.scene, Rewards) and a.scene.game == "rummy"
    x, y, w, h = dict(a.scene.cells)["rummy-hard"]
    tick(a, click=(x + w * .5, y + h * .6))
    assert a.settings.skin == "" and a.settings.back and a.settings.face
    until(lambda: place.server.find("ann").skin == "", a)
    tick(a, click=(x + w - 50, y + 24))
    assert a.settings.skin == "rummy-hard-dice"
    tick(a, click=(x + w - 50, y + 24))
    assert a.settings.look[2:] == ("", "", "", "")
    tick(a, click=dict(a.scene.cells).get("rummy-medium")[:2])
    tick(a, keys=[pygame.K_ESCAPE])
    assert isinstance(a.scene, A.Home)
    a.sign_out()
    assert not a.settings.won and not a.settings.wear


def test_a_win_without_a_connection(world, ready):  # noqa: F811
    place, _ = ready  # noqa: F811
    a = world()
    enter(a, place, "Ann")
    until(lambda: a.settings.sets, a)
    a.hang_up()
    a.go_home()
    a.beat("dice", "easy")
    a.beat("dice", "easy")
    assert A.Settings().owed == [["Ann", "dice-easy"]]
    a.settings.owed.append(["Bo", "rummy-hard"])                # someone else who played on this device
    a.go_online()
    until(lambda: a.overlay == "prize", a)
    assert a.settings.won == ["dice-easy"] and a.settings.owed == [["Bo", "rummy-hard"]] and place.server.skins.wins.of("bo") == []


def test_not_in_the_middle_of_a_game(world):  # noqa: F811
    a = world()
    a.settings.skins = {f"dice-easy-{use}": ("x", "0" * 16) for use in PARTS}
    a.ui.skins.pictures = {s: pygame.Surface((64, 64), pygame.SRCALPHA) for s in a.settings.skins}
    a.go_table()
    a.intro, a.ui.skins.news = None, ["dice-easy"]
    tick(a)
    assert a.overlay is None
    a.go_home()
    tick(a)
    assert a.overlay == "prize"


@pytest.mark.parametrize("winner,counts", [(0, True), (1, False), (2, False)])
def test_only_my_own_wins_count(world, winner, counts):  # noqa: F811
    """Someone else at this PC, or a computer, does not win anything for me."""
    a = world()
    a.settings.token, a.settings.user = "x", "Ann"
    a.settings.players = [A.seat("Ann"), A.seat("Computer", True), A.seat("Guest")]
    a.go_table()
    table = a.scene
    table.game.phase = "over"
    for i, p in enumerate(table.game.players):
        p.total = 10_000 if i == winner else 500
        p.history = [p.total]
    table.finish()
    assert a.settings.owed == ([["Ann", f"dice-{table.rules.level}"]] if counts else [])


def test_a_set_for_dominoes(still, tmp_path):
    folder_with(tmp_path / "skins", ["domino-hard"])
    still.check_skins()
    ann = able(still, "Ann")
    ann.say(t="beat", game="domino", level="hard")
    skins = ann.last("skins")
    assert skins["tops"] == ["domino-hard-bone"] and list(skins["bones"]) == ["domino-hard-bone"] and skins["wear"] == ["domino-hard-dice"]
    assert not any("bone" in s for kind in ("skins", "backs", "faces") for s in skins[kind]), "older versions could not use it"
    ann.say(t="look", bone="domino-hard-bone", back="domino-hard-bone", skin="domino-hard-cards")
    assert (ann.person.bone, ann.person.back, ann.person.skin) == ("domino-hard-bone", "", "")
    bo = able(still, "Bo")
    bo.say(t="look", bone="domino-hard-bone")
    assert bo.person.bone == "" and bo.last("skins")["tops"] == []


@pytest.mark.parametrize("people, partners, winner, who", [
    (("Ann",), False, 0, ["ann"]), (("Ann",), False, 1, []), (("Ann", "Bo"), False, 1, ["bo"]),
    (("Ann", "Bo"), True, 0, ["ann"]),                          # with a computer, against Bo and a computer
    (("Ann", "Bo", "Cy"), True, 2, ["ann", "cy"]),              # both of them, against Bo and a computer
    (("Ann", "Bo", "Cy"), True, 1, []),                         # Bo's partner was the only computer
    (("Ann", "Bo", "Cy", "Di"), True, 0, [])])
def test_winning_dominoes_in_a_room(still, people, partners, winner, who):
    from tests.test_domino_net import full as dominoes
    room, _ = dominoes(still, *people, computers=(4 if partners else 3) - len(people), kind="draw", partners=partners, level="medium")
    game = room.match.game
    game.phase, game.best, game.rounds = D.OVER, winner, [[[0, 100 * (p in game.side(winner))] for p in range(len(game.names))]]
    game.totals, game.winners = [100 * (p in game.side(winner)) for p in range(len(game.names))], game.side(winner)
    for _ in range(2):
        room.publish({"do": "knock", "who": 0})
    assert [key for key in ("ann", "bo", "cy", "di") if still.skins.wins.of(key) == ["domino-medium"]] == who


@pytest.mark.parametrize("phone", [False, True])
def test_winning_at_dominoes(world, ready, phone, tmp_path):  # noqa: F811
    place, _ = ready  # noqa: F811
    folder_with(tmp_path / "skins", ["domino-easy", "rummy-hard"])
    place.server.skins = S.Skins(tmp_path / "skins")
    a = Touch().phone if phone else world()
    enter(a, place, "Ann")
    until(lambda: a.line and a.line.on and a.settings.sets, a)
    a.settings.domino.update(kind="draw", level="easy", computers=3, partners=True)
    a.go_domino()
    a.scene.start(a.scene.players)
    a.intro, table = None, a.scene
    game = table.game
    game.phase, game.best, game.rounds = D.OVER, 2, [[[0, 100 * (p in (0, 2))] for p in range(4)]]
    game.totals, game.winners = [100, 0, 100, 0], [0, 2]
    table.ended()
    until(lambda: place.server.skins.wins.of("ann") == ["domino-easy"] and a.ui.skins.news, a)
    a.go_home()
    until(lambda: a.overlay == "prize", a)
    assert [use for use, _ in a.prize.pieces] == list(PARTS) and len({spot[:2] for spot in a.prize.spots}) == 4
    for _ in range(30):
        tick(a)
    a.prize.t = a.prize.end
    tick(a, keys=[pygame.K_RETURN] if not phone else (), click=(200, a.ui.H - 80) if phone else None)
    assert a.settings.top == "domino-easy-bone" and a.settings.skin == "domino-easy-dice"
    until(lambda: place.server.find("ann").bone == "domino-easy-bone", a)
    a.go_rewards()
    assert a.scene.game == "domino"
    x, y, w, h = dict(a.scene.cells)["domino-easy"]
    for wears in ("", "domino-easy-bone"):
        tick(a, click=(x + w * .87, y + h * .6))
        assert a.settings.top == wears and a.settings.back == "domino-easy-cards"
    assert A.Settings().top == "domino-easy-bone"
    # My own set in a game alone, and the button where its colors are chosen
    a.go_domino()
    a.scene.start(a.scene.players)
    a.intro = None
    assert a.scene.bones.back == "domino-easy-bone" and a.settings.skin == "domino-easy-dice"
    assert [(e.kind, e.skin) for e in a.scene.entries] == [("bone", "domino-easy-bone")] + [("tile", "")] * 3
    a.introduce()
    for _ in range(60):
        tick(a)
    a.intro = None
    tick(a)
    if phone:
        assert any(line.startswith("M\t") and line.endswith("\tdomino-easy-bone") for line in a.ui.out)
    a.go_domino()
    a.scene.show_part(2)
    a.overlay = "dice"
    tick(a, click=(200, max(20, a.ui.H / 2 - 610) + 1010) if phone else (440, 570))
    assert a.settings.top == ""
    until(lambda: place.server.find("ann").bone == "", a)
    a.sign_out()
    assert not a.settings.tops


def test_the_back_of_the_set_on_the_table(world, ready, tmp_path):  # noqa: F811
    """Everyone sees that of whoever opened the room, if they may use it."""
    from tenthousand.domino_table import DominoTable
    from tests.test_domino_net import dominoes
    place, _ = ready  # noqa: F811
    folder_with(tmp_path / "skins", ["domino-hard"])
    place.server.skins = S.Skins(tmp_path / "skins")
    for key in ("ann", "bo"):
        place.server.skins.wins.add(key, "domino", "hard")
    apps = dominoes(world, place, ("Ann", "Bo"), 1, kind="draw")
    assert [a.scene.bones.back for a in apps] == ["", ""]
    until(lambda: apps[0].settings.tops, *apps)
    apps[0].settings.put_on("bone", "domino-hard-bone")
    apps[0].line.look(*apps[0].settings.look)
    until(lambda: place.server.find("ann").bone, *apps)
    assert place.room.extra == {"bone": "", "tops": ["domino-hard-bone", "", ""]}, "not in the middle of a game"
    apps[0].line.say(t="stop")
    until(lambda: all(getattr(a.scene, "where", "") == "room" for a in apps), *apps)
    apps[0].line.say(t="start")
    until(lambda: all(isinstance(a.scene, DominoTable) and a.scene.bones.back == "domino-hard-bone" for a in apps), *apps)
    until(lambda: all(a.ui.skins.get("domino-hard-bone") for a in apps), *apps)
    assert all([(e.kind, e.skin) for e in a.scene.entries] == [("bone", "domino-hard-bone"), ("tile", ""), ("tile", "")] for a in apps)
