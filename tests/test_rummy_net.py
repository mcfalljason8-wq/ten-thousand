"""Rummy over the internet: what the server allows and tells, and whole games through it."""
import json
import random
import time

import pygame
import pytest

from tenthousand import app as A
from tenthousand import rummy as R
from tenthousand import rummy_ai as AI
from tenthousand import rummy_match as RM
from tenthousand import rummy_table as T
from tenthousand import server as S
from tests.test_net import connect, enter, place, tick, until, world  # noqa: F401
from tests.test_rummy import c
from tests.test_server import Guest
from tests.test_server import place as still  # noqa: F401  (a server without a network, and with its own clock)


def full(server, *names, computers=0, **rules):
    guests = [Guest(server, n) for n in names]
    for g in guests:
        g.person.games.add("rummy")
    guests[0].say(t="create", game="rummy", rules=rules)
    room = next(reversed(server.rooms.values()))
    for g in guests[1:]:
        g.say(t="join", room=room.id)
    for _ in range(computers):
        guests[0].say(t="computer")
    guests[0].say(t="start")
    return room, guests


def drain(guest):
    """What this device was told, as Rummy games are not followed by Guest itself."""
    got = []
    while not guest.person.out.empty():
        got.append(json.loads(json.dumps(guest.person.out.get_nowait())))
    return got


def set_up(match, *hands, path="KD", deck="9C 9D 9H 2C", runs=()):
    game = match.game
    game.hands, game.path, game.deck, game.runs = [c(h) for h in hands], c(path), c(deck)[::-1], []
    for owner, cards in runs:
        game.put(c(cards), None, owner)
    game.current = len(hands) - 1
    game.next_turn()


def test_nobody_is_told_what_they_should_not_know(still):
    room, (ann, bo) = full(still, "Ann", "Bo", computers=1, target=100, level="hard")
    assert room.title == "Rummy" and room.rules == RM.RummyRules(100, "hard", False)
    rounds = 0
    for _ in range(6000):
        still.clock.now += .1
        room.tick()
        game = room.match.game
        for g, seat in ((ann, 0), (bo, 1)):
            for msg in drain(g):
                if msg["t"] not in ("start", "rummy"):
                    continue
                view = msg["view"]
                if view["phase"] == "over":
                    continue
                hidden = [h for k, h in enumerate(view["hands"]) if k != seat]
                assert all(type(h) is int for h in hidden) and type(view["deck"]) is int
                assert "card" not in msg.get("ev", {}) or msg["ev"]["do"] in ("discard", "call")
                if msg["t"] == "rummy" and msg["ev"]["do"] == "draw":
                    assert set(msg["ev"]) == {"do", "who", "empty"}, "which card it was stays between them and the deck"
        if game.phase == R.OVER:
            rounds += 1
            if game.winners:
                break
            ann.say(t="want", g=room.game_no, do="next")
            continue
        if game.current < 2:
            step(room, (ann, bo)[game.current])
    assert game.winners and rounds == len(game.rounds)


def step(room, guest):
    game = room.match.game
    if game.phase == R.DRAW:
        at = AI.choose_draw(game)
        guest.say(t="want", g=room.game_no, **({"do": "draw"} if at is None else {"do": "take", "card": game.path[at]}))
    elif play := AI.choose_play(game):
        guest.say(t="want", g=room.game_no, do="lay", cards=list(play[0]), to=play[1])
    else:
        guest.say(t="want", g=room.game_no, do="discard", card=AI.choose_discard(game))


def test_nobody_can_cheat(still):
    room, (ann, bo) = full(still, "Ann", "Bo")
    set_up(room.match, "4H 5H 6H 9S KC", "2S 3S 7H")
    game, before = room.match.game, None

    def wrong(who, **msg):
        nonlocal before
        before = json.dumps(room.match.view(0)), json.dumps(room.match.view(1)), room.match.step
        drain(who)
        who.say(t="want", g=room.game_no, **msg)
        assert (json.dumps(room.match.view(0)), json.dumps(room.match.view(1)), room.match.step) == before, msg
        assert drain(who)[-1]["t"] == "redo"
    wrong(bo, do="draw")
    wrong(ann, do="lay", cards=c("4H 5H 6H"), to=None)
    wrong(ann, do="discard", card=c("9S")[0])
    for card in (99, -1, None, "4", True, [1], c("QD")[0]):
        wrong(ann, do="take", card=card)
    ann.say(t="want", g=room.game_no, do="draw")
    assert game.phase == R.PLAY
    for cards in (c("2S 3S"), c("4H 5H"), c("4H 4H 5H 6H"), [1.5, 2, 3], "4H", None, [[1]], [True, 1, 2], list(range(52))):
        wrong(ann, do="lay", cards=cards, to=None)
    for to in (0, -1, "0", True, 5):
        wrong(ann, do="lay", cards=c("4H 5H 6H"), to=to)
    for do in ("next", "sudden", "deal", "__init__", None, ["draw"], "tick", "call", "pick"):
        wrong(ann, do=do)
    wrong(ann, do="discard", card=c("7H")[0])
    ann.say(t="want", g=room.game_no, do="lay", cards=c("4H 5H 6H"), to=None)
    ann.say(t="want", g=room.game_no, do="discard", card=c("9S")[0])
    assert game.current == 1 and game.pot(0) == 15
    old = room.match.step
    ann.say(t="want", g=room.game_no + 1, do="draw")
    bo.say(t="want", g=room.game_no - 1, do="draw")
    assert room.match.step == old, "from another game"


def test_discarding_from_a_deeper_pickup(still):
    room, (ann, bo) = full(still, "Ann", "Bo")
    set_up(room.match, "4H 5H 9S", "2S 3S 7H", path="6H JC KD")
    ann.say(t="want", g=room.game_no, do="take", card=c("6H")[0])
    ann.say(t="want", g=room.game_no, do="discard", card=c("KD")[0])
    assert room.match.game.current == 0, "first the run"
    ann.say(t="want", g=room.game_no, do="lay", cards=c("4H 5H 6H"), to=None)
    assert ann.last("rummy")["view"]["picked"] == [], "so that 2.5.0 lets them, too"
    ann.say(t="want", g=room.game_no, do="discard", card=c("KD")[0])
    assert room.match.game.current == 1 and room.match.game.path == c("KD")


def test_the_first_to_call_a_rummy_gets_it(still):
    room, (ann, bo, cy) = full(still, "Ann", "Bo", "Cy")
    set_up(room.match, "7H 9S KS", "2S 3D", "JC QD", runs=[(1, "4H 5H 6H")])
    seven = c("7H")[0]
    ann.say(t="want", g=room.game_no, do="draw")
    ann.say(t="want", g=room.game_no, do="discard", card=seven)
    ann.say(t="want", g=room.game_no, do="call", card=seven)
    assert room.match.game.path[-1] == seven, "not by whoever discarded it"
    bo.say(t="want", g=room.game_no, do="call", card=c("KD")[0])
    cy.say(t="want", g=room.game_no, do="call", card=seven)
    bo.say(t="want", g=room.game_no, do="call", card=seven)
    assert room.match.game.pot(2) == 5 and room.match.game.current == 1
    assert [m["ev"]["who"] for m in drain(bo) if m["t"] == "rummy" and m["ev"]["do"] == "call"] == [2]


def test_away_and_back(still):
    room, (ann, bo) = full(still, "Ann", "Bo")
    room.match.game.current = 1
    still.part(bo.person)
    for _ in range(300):
        still.clock.now += .1
        room.tick()
    assert room.match.step == 0, "they get some time to come back"
    for _ in range(400):
        still.clock.now += .1
        room.tick()
    assert room.seats[1].cpu and room.match.game.current == 0 and room.match.step > 1
    bo = Guest(still, "Bo")
    bo.say(t="join", room=room.id)
    assert "too old" in [m for m in drain(bo) if m["t"] == "out"][-1]["why"]
    bo.person.games.add("rummy")
    bo.say(t="join", room=room.id)
    start = [m for m in drain(bo) if m["t"] == "start"][-1]
    assert not room.seats[1].cpu and start["n"] == room.match.step and start["view"]["hands"][1] == room.match.game.hands[1]


def test_older_versions_only_play_10000(still):
    ann, old = Guest(still, "Ann"), Guest(still, "Old")
    ann.person.games.add("rummy")
    ann.say(t="invite", name="Old", game="rummy", rules={})
    assert not still.rooms and "update" in ann.last("note")["why"]
    ann.say(t="invite", name="Old", rules={})
    assert old.last("invite")["game"] == "dice"


def test_sudden_death_on_the_server(still):
    room, (ann, bo) = full(still, "Ann", "Bo", computers=1, sudden=True, target=100)
    match = room.match
    match.game.finish(None)
    match.game.totals = [120, 120, 120]
    bo.say(t="want", g=room.game_no, do="sudden")
    ann.say(t="want", g=room.game_no, do="next")
    assert match.duel is None and match.game.phase == R.OVER, "only the owner, and only what the rule says"
    ann.say(t="want", g=room.game_no, do="sudden")
    match.duel.cards = {0: c("QD 2S 3S"), 1: c("QC QS QH"), 2: c("9D 9C 9H")}
    ann.say(t="want", g=room.game_no, do="pick", i=0)
    ann.say(t="want", g=room.game_no, do="pick", i=1)
    assert match.duel.picks[0] == 0
    assert match.view(1)["duel"]["cards"] == [], "not before everyone has picked"
    for _ in range(40):
        still.clock.now += .1
        room.tick()
    assert 2 in match.duel.picks
    bo.say(t="want", g=room.game_no, do="pick", i=2)
    assert match.duel.done and [0, c("QD")[0]] in match.view(1)["duel"]["cards"]
    for _ in range(60):
        still.clock.now += .1
        room.tick()
    assert match.duel.players == [0, 1] and not match.duel.picks
    match.duel.cards = {0: c("QD 2S 3S"), 1: c("AC QS QH")}
    ann.say(t="want", g=room.game_no, do="pick", i=0)
    bo.say(t="want", g=room.game_no, do="pick", i=0)
    for _ in range(60):
        still.clock.now += .1
        room.tick()
    assert match.game.winners == [1] and match.over


# ---- the real app through the real server -----------------------------------------------------
@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(RM, "PACE", dict.fromkeys(RM.PACE, .01))
    monkeypatch.setattr(S, "TALK", (10_000, 1000))       # nobody plays this fast


def rummy(world, place, names=("Ann", "Bo"), computers=0, **options):  # noqa: F811
    def make():
        app = world()
        app.settings.game = "rummy"
        app.settings.rummy.update({"target": 100, "level": "easy", "sudden": False, **options})
        return app
    apps = connect(None, place, names, computers=computers, make=make)
    apps[0].scene.wire.say(t="start")
    until(lambda: all(isinstance(a.scene, T.RummyTable) for a in apps), *apps)
    return apps


def act(app):
    """Whoever sits here plays as a computer would, by the table's own ways."""
    t = app.scene
    if not isinstance(t, T.RummyTable):
        return
    if t.mode == "over" and t.decides and not t.game.winners and t.asked <= 0:
        t.next_step()[1]()
    elif t.mode == "sudden" and t.ME in t.duel.players and t.ME not in t.duel.picks:
        t.pick(1)
    elif t.mine and t.mode == "play":
        game = t.game
        if game.phase == R.DRAW:
            at = AI.choose_draw(game) if random.random() < .8 else None
            t.draw_card() if at is None else t.take(at)
        elif play := AI.choose_play(game):
            t.lay(*play)
        else:
            t.discard(AI.choose_discard(game))


def same(apps, place):  # noqa: F811
    """Every device shows what the server has, and no more."""
    game = place.room.match.game
    for a in apps:
        t = a.scene
        seen = t.game
        assert [r.cards for r in seen.runs] == [r.cards for r in game.runs] and seen.path == game.path
        assert seen.totals == game.totals and seen.hands[t.ME] == game.hands[t.ME]
        assert [len(h) for h in seen.hands] == [len(h) for h in game.hands] and len(seen.deck) == len(game.deck)
        if game.phase != R.OVER:
            assert all(x >= 52 for k, h in enumerate(seen.hands) if k != t.ME for x in h)
        everything = [*seen.deck, *seen.path, *(x for h in seen.hands for x in h), *(x for r in seen.runs for x in r.cards)]
        cards = [*game.deck, *game.path, *(x for h in game.hands for x in h), *(x for r in game.runs for x in r.cards)]
        assert len(set(everything)) == len(everything) == len(cards)


def play(apps, stop, seconds=50):
    def go():
        for a in apps:
            act(a)
        return stop()
    until(go, *apps, seconds=seconds, dt=.3)


@pytest.mark.parametrize("names,computers", [(("Ann", "Bo"), 0), (("Ann", "Bo", "Cy"), 2)])
def test_whole_games(world, place, quick, names, computers):  # noqa: F811
    random.seed(5)
    apps = rummy(world, place, names, computers)
    tables = [a.scene for a in apps]
    assert [t.ME for t in tables] == list(range(len(names))) and tables[1].name(0) == "Ann" and tables[1].name(1) == "You"
    assert [*tables[1].regions()][-1] == 1, "my own part of the felt is next to my hand"
    play(apps, lambda: all(a.scene.mode == "over" and a.scene.game.winners for a in apps))
    time.sleep(.1)
    tick(*apps)
    same(apps, place)
    assert max(tables[0].game.totals) >= 100 and all(t.game.rounds == tables[0].game.rounds for t in tables)
    assert tables[0].leave_label == "Back to room" and tables[1].leave_label == "Leave"
    tables[0].play_again()
    until(lambda: all(a.scene not in tables and isinstance(a.scene, T.RummyTable) for a in apps), *apps)
    apps[0].scene.end_for_all()
    until(lambda: all(a.scene.wire.room is not None and a.scene.where == "room" for a in apps
                      if hasattr(a.scene, "where")) and all(hasattr(a.scene, "where") for a in apps), *apps)
    assert apps[1].scene.about.startswith("to 100, easy")
    tick(apps[1], keys=[])
    apps[1].overlay = "scoring"
    tick(apps[1])


def test_thrown_out_and_straight_back(world, place, quick, monkeypatch):  # noqa: F811
    """Losing the line in the middle of a game, again and again, changes nothing about it."""
    random.seed(5)
    monkeypatch.setattr(S, "TALK", (20, 5))
    apps = rummy(world, place)
    tables = [a.scene for a in apps]
    play(apps, lambda: all(isinstance(a.scene, T.RummyTable) and a.scene.mode == "over" and a.scene.game.winners for a in apps))
    assert any(a.scene not in tables for a in apps), "it did happen"
    same(apps, place)


@pytest.mark.parametrize("hands", [("4H 5H 6H 7S 9S KC JS", "2S 3S"), ("4H 5H", "2S 3S 5D 7H 9C QH KS"), ("4H 5H 6H", ""),
                                   ("4H 5H 6H 7S 9S KC JS QC", "2S 3S 5D 7H 9C QH KS")])
def test_coming_back_whatever_everyone_holds(world, place, quick, hands):  # noqa: F811
    apps = rummy(world, place)
    ann, bo = apps
    match = place.room.match
    set_up(match, *hands, path="JD 7D 8C", runs=[(1, "4C 5C 6C")])
    match.step, match.ready = 9, float("inf")
    bo.scene.quit_game()
    until(lambda: bo.scene.where == "hall" and bo.scene.wire.rooms and bo.scene.wire.rooms[0]["mine"], *apps)
    match.ready = float("inf")                  # the computer in the empty chair waits
    bo.scene.wire.join(bo.scene.wire.rooms[0]["room"])
    until(lambda: isinstance(bo.scene, T.RummyTable), *apps)
    same([bo], place)


def test_moves_shown_on_the_other_screen(world, place, quick):  # noqa: F811
    apps = rummy(world, place)
    ann, bo = apps
    match = place.room.match

    def deal():
        set_up(match, "4H 5H 6H 7S 9S KC", "2S 3S 7H QH", path="JD 7D 8C")
        for i, s in enumerate(place.room.seats):
            place.room.table("start", i, **place.room.so_far(i), )
    match.step = 1
    place.loop.call_soon_threadsafe(deal)
    old = [a.scene for a in apps]
    until(lambda: all(a.scene not in old for a in apps), *apps)
    a, b = ann.scene, bo.scene
    assert a.mine and not b.mine and b.game.hands[1] == c("2S 3S 7H QH") and all(x > 51 for x in b.game.hands[0])
    spot = b.sprites[b.game.deck[-1]]
    assert (spot.x, spot.y) == T.DECK, "nothing moves for someone who comes in late"
    a.draw_card()
    a.draw_card()
    until(lambda: b.game.phase == R.PLAY and a.game.phase == R.PLAY, *apps, dt=.01)
    assert len(b.game.hands[0]) == 7 and "Ann drew from the deck." in b.news and "You drew from the deck." in a.news
    a.lay(c("4H 5H 6H"), None)
    until(lambda: b.game.runs, *apps, dt=.001)
    s = b.sprites[c("4H")[0]]
    assert s.face < 1 or s.moving, "it is turned over on its way from Ann's hand"
    assert b.game.pot(0) == 15 and "Ann laid down 3 cards." in b.news
    until(lambda: a.game.runs and a.asked <= 0, *apps)
    a.discard(c("KC")[0])
    until(lambda: b.mine, *apps)
    b.take(3)
    until(lambda: c("KC")[0] in b.game.hand and len(a.game.hands[1]) == 5, *apps)
    assert all(x > 51 for x in a.game.hands[1]), "Ann remembers it, but her screen shows the back"
    b.asked = 0
    b.lay(c("7H"), 0)
    until(lambda: a.game.pot(1) == 5, *apps)
    b.asked = 0
    b.discard(c("KC")[0])
    until(lambda: b.game.path[-1] == c("QH")[0] or b.asked <= 0, *apps)
    assert c("KC")[0] in b.game.hand, "not the card just picked up"
    same(apps, place)


def test_going_back_and_the_menu(world, place, quick):  # noqa: F811
    apps = rummy(world, place, ("Ann", "Bo", "Cy"))
    ann, bo, cy = apps
    play(apps, lambda: place.room.match.step > 12)
    tick(bo, keys=[pygame.K_ESCAPE])
    assert bo.overlay == "menu"
    tick(bo)
    bo.scene.quit_game()
    until(lambda: bo.scene.where == "hall" and bo.scene.wire.rooms and bo.scene.wire.rooms[0]["mine"], *apps)
    assert "Rummy" in bo.scene.room_lines(bo.scene.wire.rooms[0])[1]
    tick(bo)
    until(lambda: "computer" in ann.scene.standing(1), *apps)
    bo.scene.wire.join(bo.scene.wire.rooms[0]["room"])
    until(lambda: isinstance(bo.scene, T.RummyTable) and "computer" not in ann.scene.standing(1), *apps)
    ann.scene.wire.talk("hello")
    until(lambda: bo.line.unread == 1, *apps)
    assert "Ann: hello" in bo.scene.toast[0]
    tick(bo, click=(980 + 144 + 30, 760))
    assert bo.overlay == "chat"
    tick(bo)
    ann.scene.end_for_all()
    until(lambda: all(hasattr(a.scene, "where") for a in apps), *apps)


def test_choosing_rummy_in_the_lobby(world, place):  # noqa: F811
    a, b = world(), world()
    for app, name in ((a, "Ann"), (b, "Bo")):
        enter(app, place, name)
        until(lambda: app.scene.where == "hall", app)
    until(lambda: a.scene.others, a, b)
    tick(a, click=(526, 268))                   # Invite
    assert a.scene.where == "new" and a.scene.guest == "Bo"
    tick(a, click=(330, 413))
    tick(a, click=(1100, 535))                  # hard
    tick(a, click=(1100, 746))
    until(lambda: b.overlay == "invite" and a.scene.where == "room", a, b)
    assert b.invite_text()[0] == "Ann invites you to play Rummy"
    b.answer_invite(True)
    until(lambda: b.scene.where == "room", a, b)
    assert b.scene.wire.rules.level == "hard" and b.scene.about == "to 500, hard computers"
    assert A.Settings().game == "rummy"
    # An older server only knows 10,000
    a.scene.wire.leave()
    a.line.games = {"dice"}
    until(lambda: a.scene.where == "hall", a, b)
    tick(a, click=(1100, 746))
    until(lambda: a.scene.where == "room", a, b)
    assert a.scene.wire.game == "dice"


@pytest.mark.parametrize("spoil", [lambda v: v.pop("path"), lambda v: v.update(now=9), lambda v: v.update(deck=-1),
                                   lambda v: v.update(path=[1, 1]), lambda v: v["hands"].pop(), lambda v: v.update(phase="x"),
                                   lambda v: v.update(runs=[["set", [1, 2], [0]]]), lambda v: v.update(totals=[1]),
                                   lambda v: v.update(duel={"players": [0], "picks": [[0, 7]], "cards": []})])
def test_nonsense_from_the_server(spoil):
    match = RM.RummyMatch(["A", "B"], RM.RummyRules(), lambda: 0)
    seen, view = RM.Seen(["A", "B"], RM.RummyRules(), 0), json.loads(json.dumps(match.view(0, True)))
    seen.take_in(view, fresh=True)
    spoil(view)
    with pytest.raises((ValueError, KeyError, TypeError, IndexError, AttributeError)):
        seen.take_in(view, 1)


def test_pictures_on_cards(world, place, tmp_path, monkeypatch):
    """Everyone sees the back someone may use, on that person's cards and on the deck when they deal."""
    import json as J

    from tenthousand import server as S
    from tests.test_app import picture
    folder = tmp_path / "skins"
    folder.mkdir()
    (folder / "die.png").write_bytes(picture())
    (folder / "sun.png").write_bytes(picture(100, 140))
    (folder / "skins.json").write_text(J.dumps({"die": {"name": "Die", "picture": "die.png", "for": ["Ann"]},
                                                "sun": {"name": "Sun", "picture": "sun.png", "for": ["Ann"]}}))
    place.server.skins = S.Skins(folder)
    monkeypatch.setattr(A, "settings_path", lambda: tmp_path / "data" / "settings.json")
    a, b = connect(world, place)
    until(lambda: a.settings.back == "sun" and a.ui.skins.get("sun") and place.server.find("ann").back == "sun", a, b)
    assert a.settings.skin == "die" and a.settings.wear == ["die"] and a.settings.hold == ["sun"]
    assert not b.settings.hold and not b.settings.back
    a.scene.wire.leave()
    b.scene.wire.leave()
    until(lambda: a.scene.where == b.scene.where == "hall" and not a.line.rooms, a, b)
    a.settings.game = "rummy"
    a.scene.new_game()
    until(lambda: a.scene.where == "room" and [r["room"] for r in b.line.rooms] == [a.line.room], a, b)
    b.scene.wire.join(a.line.room)
    until(lambda: a.scene.where == "room" and len(a.scene.wire.players) == 2, a, b)
    a.scene.wire.say(t="start")
    until(lambda: all(isinstance(x.scene, T.RummyTable) for x in (a, b)), a, b)
    ann, bo = a.scene.ME, b.scene.ME
    until(lambda: b.ui.skins.get("sun"), a, b)
    assert a.scene.game.dealer == ann
    for app in (a, b):                          # the cards being dealt come from Ann's deck
        app.scene.new_round()
        app.scene.place()
        assert {app.scene.sprites[c].back for h in app.scene.game.hands for c in h} == {"sun"}
    for app in (a, b):
        t = app.scene
        for dealer, back in ((ann, "sun"), (bo, "sun" if app is a else "")):
            t.game.dealer = dealer
            for s in t.sprites.values():
                s.arrive()
            t.place()
            assert {t.sprites[c].back for c in t.game.deck} == {back}
            assert t.backs[ann] == "sun" and t.backs[bo] == back, "without one, the same as the deck"
    assert {b.scene.sprites[c].back for c in b.scene.game.hands[ann]} == {"sun"}
    assert {a.scene.sprites[c].back for c in a.scene.game.hands[bo]} == {"sun"}
    # Another choice is told to the server
    a.settings.next_back()
    a.line.look(*a.settings.look)
    assert a.settings.back == "" and a.settings.back_name == "classic"
    until(lambda: place.server.find("ann").back == "", a, b)
    assert place.server.find("ann").skin == "die"


def test_computers_play_with_my_cards(world):
    app = world()
    app.settings.back = "sun"
    t = app.scene = T.RummyTable(app, ["Ann", "Ruby", "Jack"], 100, random.Random(1))
    t.game.put(c("5S 5C 5D"), None, 2)            # something of Jack's that is finished
    t.done.update(dict.fromkeys(c("5S 5C 5D"), 9))
    for t.game.dealer in range(3):
        t.place()
        for s in t.sprites.values():
            s.arrive()
        t.place()
        assert t.backs == ["sun"] * 3
        assert {s.back for s in t.sprites.values()} == {"sun"}


def test_who_beat_the_computer_online(world, place):
    """That counts for the winner, on their own device."""
    a, b = connect(world, place, rules=A.Rules(level="hard"), computers=1)
    a.scene.wire.say(t="start")
    until(lambda: all(isinstance(x.scene, A.Table) for x in (a, b)), a, b)
    for app in (a, b):
        app.records.clear(A.KINDS)
        for p, total in zip(app.scene.game.players, (10_500, 9_000, 10_100)):
            p.total, p.history = total, [None] * 9
        app.scene.finish()
        assert app.records.value("win") == 10_500
    assert a.records.value("level") == 3 and b.records.value("level") is None


def test_records_of_rummy_online(world, place):
    a, b = connect(world, place)
    a.scene.wire.leave()
    b.scene.wire.leave()
    until(lambda: a.scene.where == b.scene.where == "hall" and not a.line.rooms, a, b)
    a.settings.game, a.settings.rummy["level"] = "rummy", "medium"
    a.scene.new_game()
    until(lambda: a.scene.where == "room" and [r["room"] for r in b.line.rooms] == [a.line.room], a, b)
    b.scene.wire.join(a.line.room)
    until(lambda: len(a.scene.wire.players) == 2, a, b)
    a.scene.add_computer()
    until(lambda: len(a.scene.wire.players) == 3, a, b)
    a.scene.wire.say(t="start")
    until(lambda: all(isinstance(x.scene, T.RummyTable) for x in (a, b)), a, b)
    for app in (a, b):
        app.records.clear(A.KINDS)
        t = app.scene
        assert t.people == [0, 1] and t.bots
        t.game.phase, t.game.totals, t.game.rounds = R.OVER, [510, 300, 90], [[(60, 0, 60), (40, 5, 35), (0, 95, -95)]]
        t.score()
        assert app.records.value("r_win") == 510 and app.records.value("r_left") == 5, "not the computer's 95"
    assert a.records.value("r_level") == 2 and b.records.value("r_level") is None
