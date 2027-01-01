"""Texas Hold 'Em over the internet: what the server allows and tells, pro tables, looking on, and whole games."""
import json
import random
import time
from datetime import date

import pygame
import pytest

from tenthousand import app as A
from tenthousand import holdem as H
from tenthousand import holdem_ai as AI
from tenthousand import holdem_match as HM
from tenthousand import holdem_table as T
from tenthousand import net
from tenthousand import server as S
from tenthousand.purses import Purses
from tests.test_net import act, begin, connect, enter, place, tick, until, world  # noqa: F401
from tests.test_purses import Day
from tests.test_rummy_net import drain
from tests.test_server import Guest
from tests.test_server import place as still  # noqa: F401

PRO = {"pro": True, "chips": 500, "small": 5, "big": 10}


def guest(server, name):
    g = Guest(server, name)
    g.person.games |= {"rummy", "holdem"}
    server.tell_purse(g.person.key)
    return g


def full(server, *names, computers=0, **rules):
    guests = [guest(server, n) for n in names]
    guests[0].say(t="create", game="holdem", rules=rules)
    room = next(reversed(server.rooms.values()))
    for g in guests[1:]:
        g.say(t="join", room=room.id)
    for _ in range(computers):
        guests[0].say(t="computer")
    guests[0].say(t="start")
    return room, guests


def run(server, seconds, *rooms):
    for _ in range(int(seconds * 10)):
        server.clock.now += .1
        for room in rooms or list(server.rooms.values()):
            room.tick()


def move(room, g, do=None, to=0):
    game = room.match.game
    if do is None:
        do, to = AI.choose(game, random.Random(3), AI.EASY)
    g.say(t="want", g=room.game_no, do=do, to=to)


def test_rules_from_the_network():
    assert HM.read_rules({}) == HM.HoldemRules()
    assert HM.read_rules({"chips": 77, "rise": True, "level": [], "ante": 1}) == HM.HoldemRules()
    wild = HM.read_rules({"pro": True, "chips": 100, "big": 900, "small": 800, "stake": -5, "limit": 1})
    assert (wild.chips, wild.big, wild.small, wild.stake, wild.limit) == (100, 20, 20, 0, False)
    assert HM.read_rules({"pro": True, "chips": "x"}).chips == 1000


def test_nobody_is_told_what_they_should_not_know(still):
    room, (ann, bo) = full(still, "Ann", "Bo", computers=2, chips=500, rise=5)
    cy = guest(still, "Cy")
    cy.say(t="watch", room=room.id)
    hidden = 0
    for _ in range(9000):
        run(still, .1, room)
        game = room.match.game
        for g, seat in ((ann, 0), (bo, 1), (cy, None)):
            for msg in drain(g):
                if msg["t"] not in ("start", "holdem"):
                    continue
                view, ev = msg["view"], msg.get("ev", {})
                assert not {"deck", "cards"} & {*view, *ev} and type(view["burnt"]) is int
                able = [p for p in view["dealt"] if p not in view["folded"] and view["stacks"][p]]
                live = [p for p in view["dealt"] if p not in view["folded"]]
                for p, h in enumerate(view["hands"]):
                    if p == seat or type(h) is int:
                        hidden += type(h) is int
                        continue
                    assert p in live and len(live) > 1 and (view["phase"] == "over" or view["now"] is None and len(able) < 2)
        if room.match.over:
            break
        if game.current in (0, 1):
            move(room, (ann, bo)[game.current])
    assert room.match.over and hidden > 100
    assert sum(game.stacks) == 2000


def test_nobody_can_cheat(still):
    room, (ann, bo) = full(still, "Ann", "Bo")
    cy = guest(still, "Cy")
    cy.say(t="watch", room=room.id)
    game = room.match.game
    now, other = (ann, bo) if game.current == 0 else (bo, ann)

    def wrong(who, **msg):
        before = json.dumps(room.match.view(0)), room.match.step
        drain(who)
        who.say(t="want", g=room.game_no, **msg)
        assert (json.dumps(room.match.view(0)), room.match.step) == before, msg
        assert who is cy or drain(who)[-1]["t"] == "redo"
    for do in ("fold", "call", "raise", "check"):
        wrong(other, do=do, to=60)
        wrong(cy, do=do, to=60)
    for to in (0, -5, 25, 99999, "60", None, 60.0, True, [60]):
        wrong(now, do="raise", to=to)
    for do in ("check", "deal", "go", "buy", "quit", "tick", "__init__", None, ["fold"]):
        wrong(now, do=do)
    now.say(t="want", g=room.game_no + 1, do="fold")
    assert room.match.step == 0
    now.say(t="want", g=room.game_no, do="raise", to=60)
    assert room.match.step == 1 and game.high == 60


def test_a_pro_table_takes_chips_and_gives_them_back(still):
    room, (ann, bo) = full(still, "Ann", "Bo", computers=1, **PRO)
    purses, game = still.purses, room.match.game
    assert purses.has("ann") == purses.has("bo") == 500 and room.inside == {0, 1}
    assert {level.name for level in room.match.levels} <= {"Easy", "Medium", "Hard"}
    while game.current != 0:
        run(still, .1, room)
        if game.current == 1:
            move(room, bo, "call" if game.to_call else "check")
        assert game.phase != H.OVER
    before, put = game.stacks[0], game.put[0]
    ann.say(t="leave")
    assert purses.has("ann") == 500 + before and 0 in game.folded and game.put[0] == put, "what was bet stays in the pot"
    assert purses.people["ann"]["at"] == {} and bo.last("purse")
    assert [m["ev"] for m in bo.got if m["t"] == "holdem"][-1] == {"do": "quit", "who": 0}
    for _ in range(4000):
        run(still, .1, room)
        if room.match is None or room.match.over:
            break
        if game.current == 1:
            move(room, bo)
        if game.phase == H.OVER and 1 in room.inside:
            assert purses.worth(purses.people["bo"]) == 500 + game.stacks[1]
    if room.match and room.match.over:
        assert purses.people["bo"]["at"] == {} and game.winners[0] in (1, 2)


def bust(room, seat):
    """This one loses everything in the hand that is on."""
    game = room.match.game
    game.stacks[seat], game.put[seat] = 0, game.put[seat] + game.stacks[seat]
    game.folded.add(seat)
    game.current = None
    room.match.ready = 0


def test_buying_in_again(still):
    room, (ann, bo) = full(still, "Ann", "Bo", computers=1, **PRO)
    game = room.match.game
    ann.say(t="want", g=room.game_no, do="buy")
    assert still.purses.has("ann") == 500, "not with chips on the table"
    bust(room, 0)
    for _ in range(600):
        run(still, .1, room)
        if game.phase == H.OVER:
            break
        if game.current == 1:
            move(room, bo, "call" if game.to_call else "check")
    assert game.phase == H.OVER and not game.stacks[0] and room.inside == {1}
    ann.say(t="want", g=room.game_no, do="buy")
    assert game.stacks[0] == 500 and still.purses.has("ann") == 0 and room.inside == {0, 1} and 0 not in game.gone
    bust(room, 0)
    game.phase = H.RIVER
    run(still, .2, room)
    ann.say(t="want", g=room.game_no, do="buy")
    assert "not enough" in ann.last("note")["why"] and not game.stacks[0]


def test_you_need_the_chips_for_the_buy_in(still):
    ann = guest(still, "Ann")
    ann.say(t="create", game="holdem", rules={**PRO, "chips": 1500})
    assert not still.rooms and "1,500" in ann.last("note")["why"]
    ann.say(t="create", game="holdem", rules=PRO, alone=3, names=["Ruby", "Jack", 5])
    room = still.rooms[1]
    assert [s.name for s in room.seats] == ["Ann", "Ruby", "Jack", "Computer"] and room.match and ann.last("start")["you"] == 0
    ann.say(t="leave")
    still.refresh()
    assert not still.rooms and still.purses.worth(still.purses.people["ann"]) >= 990, "only a blind can be lost"


def test_nobody_waits_for_nothing(still):
    ann = guest(still, "Ann")
    ann.say(t="create", game="holdem", rules=PRO, alone=2)
    room, game = still.rooms[1], still.rooms[1].match.game
    while game.phase != H.OVER:
        if game.current == 0:
            move(room, ann, "fold")
        run(still, .1, room)
        if 0 in game.folded and game.current is not None:
            before = room.match.ready
            room.match.wait()
            assert room.match.ready - still.clock.now < .7
            room.match.ready = before
    assert room.match.ready - still.clock.now > 3
    ann.say(t="want", g=1, do="next")
    run(still, .2, room)
    assert game.hand_no == 2 and game.phase != H.OVER
    ann.say(t="want", g=1, do="next")
    assert game.hand_no == 2


def test_the_owner_cannot_take_back_a_bad_hand(still):
    room, (ann, bo) = full(still, "Ann", "Bo", **PRO)
    ann.say(t="stop")
    assert room.match and room.closing
    while room.match:
        game = room.match.game
        if game.current is not None:
            move(room, (ann, bo)[game.current], "call" if game.to_call else "check")
        run(still, .1, room)
    chips = [still.purses.people[k] for k in ("ann", "bo")]
    assert sum(c["chips"] for c in chips) == 2000 and all(c["at"] == {} for c in chips) and room.game_no == 1


def test_away_from_a_pro_table(still):
    room, (ann, bo) = full(still, "Ann", "Bo", **PRO)
    still.part(ann.person)
    run(still, 40, room)
    assert room.inside == {0, 1}
    for _ in range(4000):                       # hands go by, folded or checked, until they are taken out
        run(still, .1, room)
        game = room.match and room.match.game
        if not game or 0 not in room.inside:
            break
        if game.current == 1:
            move(room, bo, "call" if game.to_call else "check")
    assert 0 not in room.inside and still.purses.people["ann"]["at"] == {} and 0 < still.purses.has("ann")


def test_casual_wins_fill_the_purse_once_a_day(still):
    ann = guest(still, "Ann")
    for level in ("easy", "easy", "hard", "cheat"):
        ann.say(t="won", game="holdem", level=level)
    assert still.purses.has("ann") == 1000 + 500 + 2000 and ann.last("purse")["beat"] == ["easy", "hard"]
    room, (bo,) = full(still, "Bo", computers=1, level="medium")
    room.match.game.stacks, room.match.game.phase = [2000, 0], H.OVER
    room.count(True)
    room.count(True)
    assert still.purses.has("bo") == 2000


def test_a_new_month_closes_the_tables(still):
    day = Day()
    still.purses, still.day = Purses(None, day), day.now
    room, (ann, bo) = full(still, "Ann", "Bo", **PRO)
    still.purses.people["bo"]["hands"] = 1
    day.now = date(2027, 1, 1)
    still.check_day()
    assert room.match is None and ann.last("lobby") and still.purses.has("ann") == 1000
    news = ann.last("purse")["news"]
    assert news["month"] == "2026-12" and news["ranking"][0][:3] == ["Bo", 1000, 1000]
    ann.say(t="cheered", month="2026-12")
    ann.say(t="purse")
    assert ann.last("purse")["news"] is None


def test_the_chips_of_a_day_can_be_set(tmp_path, capsys):
    path = tmp_path / "accounts.json"
    assert S.look_after(["chips", "2,500"], path) == 0 and S.look_after(["chips"], path) == 0
    assert capsys.readouterr().out.count("2,500") == 2
    server = S.Server("x" * 10, conf=tmp_path / "server.json")
    server.check_conf()
    assert server.purses.daily == 2500
    (tmp_path / "server.json").write_text("{", "utf-8")
    server.check_conf()
    assert server.purses.daily == 2500
    with pytest.raises(ValueError):
        S.look_after(["chips", "3"], path)


def test_older_versions_are_not_confused(still):
    old, ann = Guest(still, "Old"), guest(still, "Ann")
    ann.say(t="create", game="holdem", rules={}, alone=1)
    still.refresh()
    hall = old.last("hall")
    assert all(len(p) == 4 for p in hall["people"]) and hall["rooms"][0]["watch"] is False
    old.say(t="watch", room=1)
    assert "too old" in old.last("out")["why"] and not old.last("purse")


@pytest.mark.parametrize("game", ["dice", "rummy", "holdem"])
def test_looking_on(still, game):
    ann, bo, cy = (guest(still, n) for n in ("Ann", "Bo", "Cy"))
    ann.say(t="create", game=game, rules={})
    room = still.rooms[1]
    cy.say(t="watch", room=1)
    assert "not started" in cy.last("out")["why"]
    bo.say(t="join", room=1)
    ann.say(t="start")
    cy.say(t="watch", room=1)
    assert cy.last("start")["you"] == -1 and ann.last("watchers")["names"] == ["Cy"] and cy.person.state == "watching"
    cy.say(t="chat", text="Go Ann!")
    ann.say(t="chat", text="Thanks")
    assert bo.last("chat")["line"] == ["Ann", "Thanks"] and cy.last("chat")["line"] == ["Ann", "Thanks"]
    assert ["Cy", "Go Ann!"] in list(room.chat)
    for kind in ("start", "stop", "kick", "rules", "computer", "want", "seen", "sel"):
        cy.say(t=kind, seat=0, g=1, n=0, do="fold", dice=[], rules={})
    assert room.match and len(room.people) == 2
    cy.say(t="again")
    still.part(cy.person)
    assert not room.watchers and ann.last("watchers")["names"] == []
    cy = guest(still, "Cy")
    cy.say(t="watch", room=1)
    ann.say(t="stop")
    assert "over" in cy.last("out")["why"] and cy.person.room is None and not room.watchers


def test_pictures_and_talk_from_anywhere(still):
    ann, bo = guest(still, "Ann"), guest(still, "Bo")
    ann.say(t="create", game="dice", rules={}, alone=1)
    ann.say(t="hall", text="Anyone there?")
    assert bo.last("says")["line"] == ["Ann", "Anyone there?"] and not ann.last("chat")
    still.skins.all = {"star": ("Star", "0" * 16, b"", "dice", None), "moon": ("Moon", "1" * 16, b"", "face", {"bo"})}
    ann.say(t="look", body=[1, 2, 3], pips=[4, 5, 6], skin="star", back="", face="moon")
    assert ann.person.skin == "star" and ann.person.look[2] == "", "the moon is not hers, and what is on her dice stays there"
    bo.say(t="look", body=[1, 2, 3], pips=[4, 5, 6], skin="star", back="", face="moon")
    assert ann.last("hall")["looks"]["Bo"] == [[1, 2, 3], [4, 5, 6], "moon", ""]


# -- through real connections --
def table_of(world, place, names, computers=0, **cfg):
    """Everyone at a table of Hold 'Em, and one more device."""
    *apps, extra = [world() for _ in (*names, "")]
    for a, name in zip(apps, names):
        a.settings.holdem.update(cfg)
        a.settings.game = "holdem"
        enter(a, place, name)
        until(lambda: a.scene.where == "hall" and a.line.purse, *apps[:apps.index(a) + 1])
    apps[0].scene.new_game()
    until(lambda: apps[0].scene.where == "room" and all(a.line.rooms for a in apps), *apps)
    for a in apps[1:]:
        a.line.join(a.line.rooms[0]["room"])
    for _ in range(computers):
        apps[0].scene.add_computer()
    until(lambda: all(len(a.line.players) == len(names) + computers for a in apps), *apps)
    apps[0].line.say(t="start")
    until(lambda: all(isinstance(a.scene, T.HoldemTable) for a in apps), *apps)
    return apps, extra


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(HM, "PACE", {k: (.01, .02) if k == "think" else .03 for k in HM.PACE})
    monkeypatch.setattr(S, "PACE", dict.fromkeys(S.PACE, 0))
    monkeypatch.setattr(A.App, "SHOW", False)


def same(app, room):
    """What a device shows is what the server knows, as far as they may know it."""
    game, true = app.scene.game, room.match.game
    for what in ("stacks", "bets", "put", "board", "folded", "current", "phase", "high", "step", "results", "values", "gone", "pot", "won"):
        assert getattr(game, what) == getattr(true, what), what
    if app.scene.ME >= 0:
        assert game.hands[app.scene.ME] == true.hands[app.scene.ME] and game.winners == true.winners


def test_a_whole_game_with_someone_watching(world, place, quick):
    # One computer: two of them can go on for long after the people are out
    (a, b), c = apps, _ = table_of(world, place, ("Ann", "Bo"), computers=1, chips=500, rise=5, level="medium")
    c.settings.game = "holdem"
    enter(c, place, "Cy")
    until(lambda: c.scene.where == "hall" and c.line.rooms, *apps, c)
    c.line.watch(c.line.rooms[0]["room"])
    until(lambda: isinstance(c.scene, T.HoldemTable), *apps, c)
    room, r = place.room, random.Random(2)
    assert c.scene.ME == -1 and not c.scene.mine
    until(lambda: a.line.watchers == ["Cy"], a, b, c)
    end, checks = time.monotonic() + 120, 0     # how long it takes is luck
    while not all(x.scene.mode == "over" for x in (a, b, c)):
        assert time.monotonic() < end
        tick(a, b, c, dt=.3)
        for x in (a, b):
            if x.scene.mine:
                same(x, room) if room.match.step == x.line.step else None
                game = x.scene.game             # boldly, so that it is over soon
                x.scene.act(*(H.RAISE, x.scene.limits()[1]) if game.can_raise and r.random() < .4 else
                            (H.CALL if game.to_call else H.CHECK, 0))
        assert all(card > 51 for p in c.scene.game.live for card in c.scene.game.hands[p]) or c.scene.game.showing
        if room.match.over and not checks:
            until(lambda: a.scene.game.winners and b.scene.game.winners and c.scene.game.winners, a, b, c)
            for x in (a, b, c):
                same(x, room)
            checks = 1
    assert checks and a.scene.podium and c.scene.podium
    winner = room.seats[room.match.game.winners[0]].name
    until(lambda: all(x.line.purse["chips"] == (2000 if x.line.name == winner else 1000) for x in apps), *apps)
    tick(a, b, c)
    a.scene.leave_result()
    until(lambda: a.line.room is not None and isinstance(a.scene, A.Lobby) and isinstance(c.scene, A.Lobby) and c.line.room is None, a, b, c)


def test_a_pro_table_alone_with_computers(world, place, quick):
    a = world()
    a.settings.user, a.settings.server = "", f"127.0.0.1:{place.port}"
    a.go_holdem()
    a.settings.holdem.update(tier="pro", computers=3, buy=300, small=5, big=10, limit=True)
    tick(a)
    assert not a.scene.ready
    enter(a, place, "Ann")
    until(lambda: a.line.purse and a.line.on, a)
    a.go_holdem()
    tick(a)
    assert a.scene.ready and a.scene.start_label == "Sit down"
    a.settings.holdem["buy"] = 1500
    tick(a)
    assert not a.scene.ready
    a.settings.holdem["buy"] = 300
    a.overlay = "months"
    tick(a)
    a.overlay = None
    a.scene.start(a.scene.players)
    until(lambda: isinstance(a.scene, T.HoldemTable), a)
    t = a.scene
    assert t.pro and t.game.limit and t.game.names[0] == "Ann" and len(t.game.names) == 4 and t.level is None
    until(lambda: a.line.purse["chips"] == 700, a)
    until(lambda: t.mine or t.game.phase == H.OVER, a, dt=.3)
    while not t.mine:
        until(lambda: t.mine, a, dt=.3)
    least, most = t.limits()
    assert most == min(t.game.stacks[0] + t.game.bets[0], t.game.high + t.game.pot + t.game.to_call)
    t.act(H.RAISE, least)
    until(lambda: t.game.raises[0] or t.game.hand_no > 1, a)
    t.quit_game()
    assert isinstance(a.scene, T.HoldemSetup)
    until(lambda: a.line.purse["table"] == 0 and a.line.purse["hands"] >= 0 and not place.server.rooms, a)
    assert a.line.purse["chips"] <= 1300


def test_the_champion_is_announced_once(world, place, quick):
    a = world()
    enter(a, place, "Ann")
    until(lambda: a.line.purse, a)
    place.server.purses.past = [{"month": "2026-11", "ranking": [["Mia", 9000, 8000, [[1, 2, 3], [4, 5, 6], "", ""], 5], ["Ann", 9500, 10, None, 5]]}]
    place.server.purses.people["ann"]["told"] = "2026-10"
    a.line.say(t="purse")
    until(lambda: a.line.purse["news"], a)
    a.go_holdem()
    tick(a), tick(a)
    assert a.scene.stage and a.scene.stage.title == "Mia wins November!" and a.scene.stage.done
    tick(a, keys=[pygame.K_RETURN])
    assert a.scene.stage is None
    until(lambda: place.server.purses.people["ann"]["told"] == "2026-11", a)
    tick(a), tick(a)
    assert a.overlay == "months", "how it stands comes after the champion"
    assert a.line.purse["past"] == [("2026-11", "Mia", 8000)] and a.line.purse["peaks"] == [("Ann", 9500)]
    tick(a, keys=[pygame.K_RETURN])
    assert a.overlay is None
    a.go_home()
    a.go_holdem()
    tick(a), tick(a)
    assert a.scene.stage is None and a.overlay is None, "once is enough"


def test_the_pro_series_shows_itself_once_after_signing_in(world, place):
    a = world()
    enter(a, place, "Ann")
    until(lambda: a.line.purse, a)
    a.go_holdem()
    tick(a), tick(a)
    assert a.overlay is None, "nobody has played yet"
    place.server.purses.people["ann"]["hands"] = 1
    a.line.say(t="purse")
    until(lambda: a.line.purse["ranking"], a)
    tick(a), tick(a)
    assert a.overlay == "months"
    tick(a, keys=[pygame.K_ESCAPE])
    a.go_home()
    a.go_holdem()
    tick(a), tick(a)
    assert a.overlay is None


def test_a_sound_when_someone_comes_online_and_unread_lines(world, place):
    a, b, played = world(), world(), []
    enter(a, place, "Ann")
    until(lambda: a.line.on and a.line.met is not None, a)
    a.sounds.play = lambda name, *_: played.append(name)
    a.go_holdem()
    a.scene.start(a.scene.players)
    a.intro = None
    enter(b, place, "Bo")
    until(lambda: a.line.people and b.line.on, a, b)
    tick(a)
    assert played.count("hello") == 1 and a.notice[0] == "Bo is online"
    b.line.talk("Mum, are you there?")
    until(lambda: a.line.hall_unread == 1, a, b)
    tick(a)
    assert "Mum" in a.notice[0] and a.chat_label == "Chat (1)" and "pick" in played
    a.overlay = "chat"
    tick(a)
    assert a.in_hall and a.line.news == 0
    tick(a, typed="Yes!")
    tick(a, keys=[pygame.K_RETURN])
    until(lambda: b.line.hall_chat and b.line.hall_chat[-1] == ("Ann", "Yes!"), a, b)
    b.line.meet({"Ann"})
    assert not b.line.arrived, "no news: she was there all along"
    a.go_home()
    b.line.talk("Bye")
    until(lambda: a.line.hall_unread == 1, a, b)
    tick(a)
    assert "Bye" in a.scene.status


@pytest.mark.parametrize("game", ["dice", "rummy"])
def test_watching_the_other_games(world, place, game):
    c = world()
    a, b = apps = connect(world, place, rules=A.Rules()) if game == "dice" else [world(), world()]
    if game == "rummy":
        for x, name in zip(apps, ("Ann", "Bo")):
            x.settings.game = "rummy"
            enter(x, place, name)
            until(lambda: x.scene.where == "hall", *apps[:apps.index(x) + 1])
        a.scene.new_game()
        until(lambda: a.scene.where == "room" and b.line.rooms, a, b)
        b.line.join(b.line.rooms[0]["room"])
        until(lambda: len(a.line.players) == 2 and b.line.room, a, b)
    a.line.say(t="start")
    until(lambda: all(isinstance(x.scene, A.Playing) for x in apps), a, b)
    enter(c, place, "Cy")
    until(lambda: c.scene.where == "hall" and c.line.rooms, a, b, c)
    c.line.watch(c.line.rooms[0]["room"])
    until(lambda: isinstance(c.scene, A.Playing), a, b, c)
    end = time.monotonic() + 6
    while time.monotonic() < end:
        tick(a, b, c, dt=.2, click=None)
        for x in apps:
            if game == "dice":
                act(x.scene)
            elif x.scene.mine:
                g = x.scene.game
                x.scene.draw_card() if g.phase == "draw" else x.scene.discard(next(card for card in g.hand if g.can_discard(card)))
        for spot in ((445, 400), (90, 540), (400, 700), (1190, 585), (790, 720)):
            tick(c, dt=0, click=spot)
        assert isinstance(c.scene, A.Playing) and c.line.watching
    if game == "rummy":
        assert c.scene.game.path and all(type(card) is int for h in c.scene.game.hands for card in h)
        assert c.scene.sorted_hand() == [] and c.scene.game.phase == "over" or all(card > 51 for h in c.scene.game.hands for card in h)
    else:
        assert c.scene.step > 2
    c.overlay = "chat"
    tick(c)
    c.scene.quit_game()
    until(lambda: isinstance(c.scene, A.Lobby) and not a.line.watchers, a, b, c)


@pytest.mark.parametrize("game", ["dice", "rummy", "holdem"])
def test_nobody_is_left_to_watch(still, game):
    ann, cy, late = guest(still, "Ann"), guest(still, "Cy"), guest(still, "Di")
    ann.say(t="create", game=game, rules={})
    ann.say(t="computer")
    ann.say(t="start")
    [room] = still.rooms.values()
    cy.say(t="watch", room=room.id)
    ann.say(t="leave")
    if room.id in still.rooms:                      # it is kept for a while, in case she comes back
        late.say(t="watch", room=room.id)
        assert late.person not in room.watchers
        [line] = late.last("hall")["rooms"]
        assert not line["watch"]
    line = net.Online("", "Cy", (1, 2, 3), (4, 5, 6), token="t")
    start = {**cy.last("start"), "owner": None}
    line.take(json.loads(json.dumps(start)))
    assert line.watching and line.runner == "someone" and not line.runs
    with pytest.raises(ValueError):
        line.take({**json.loads(json.dumps(start)), "you": 0})
