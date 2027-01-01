"""Spades over the internet: what the server allows and tells, and whole games through it."""
import json
import random
import time

import pytest

from tenthousand import net
from tenthousand import server as S
from tenthousand import spades as G
from tenthousand import spades_ai as AI
from tenthousand import spades_match as SM
from tenthousand import spades_table as T
from tests.test_net import connect, enter, place, tick, until, world  # noqa: F401
from tests.test_rummy_net import drain
from tests.test_server import Guest
from tests.test_server import place as still  # noqa: F401  (a server without a network, and with its own clock)


def full(server, *names, start=True, **rules):
    guests = [Guest(server, n) for n in names]
    for g in guests:
        g.person.games.add("spades")
    guests[0].say(t="create", game="spades", rules=rules)
    room = next(reversed(server.rooms.values()))
    for g in guests[1:]:
        g.say(t="join", room=room.id)
    # in these tests they sit in the order in which they came
    room.mate = next((s for s in room.seats if s.name == names[2]), None) if len(names) > 2 else False
    room.show()
    if start:
        guests[0].say(t="start")
    return room, guests


def want(room, guest, do, **what):
    guest.say(t="want", g=room.game_no, do=do, **what)


def bid_all(room, *bids):
    game = room.match.game
    for n in bids:
        game.looked[game.current] = True
        assert game.bid(n)


@pytest.mark.parametrize("jokers", [False, True])
def test_nobody_is_told_what_they_should_not_know(still, jokers):
    room, (ann, bo) = full(still, "Ann", "Bo", jokers=jokers, target=150)
    match, rng, seen, blind = room.match, random.Random(3), set(), 0
    assert [s.cpu for s in room.seats] == [False, False, True, True]
    for _ in range(60_000):
        still.clock.now += .2
        room.tick()
        game = match.game
        for g, seat in ((ann, 0), (bo, 1)):
            for msg in drain(g):
                if msg["t"] not in ("start", "spades"):
                    continue
                view, ev = msg["view"], msg.get("ev", {})
                seen.add(ev.get("do"))
                assert all(type(h) is int for k, h in enumerate(view["hands"]) if k != seat)
                if not view["looked"][seat]:
                    blind += 1
                    assert view["hands"][seat] == 13, "they have not asked for their cards yet"
                assert "card" not in ev or ev["do"] == "play"
                assert "looked" not in ev
        if game.winner is not None:
            break
        if game.phase == G.OVER:
            want(room, ann, "next")
            game.totals[1] = max(game.totals[1], min(140, game.totals[0] + 100)) if game.totals[0] < 40 else game.totals[1]
            if rng.random() < .5:
                game.looked[:] = [not game.trails(p) for p in range(4)]
        elif game.current < 2 and still.clock.now > match.ready:
            who = (ann, bo)[game.current]
            if game.phase == G.PLAY:
                want(room, who, "play", card=AI.choose(game, rng, AI.HARD))
            elif game.may_blind(game.current):
                want(room, who, "look")
            else:
                want(room, who, "bid", n=AI.choose_bid(game, rng, AI.HARD))
    assert match.over and {"bid", "play", "next"} <= seen


def test_cards_are_not_told_before_they_are_asked_for(still):
    room, (ann, bo) = full(still, "Ann", "Bo")
    game = room.match.game
    game.totals = [0, 150]
    game.dealer = 2
    game.deal()                                         # seat 3 deals, and Ann bids first
    assert game.current == 0 and not game.looked[0] and game.looked[1]
    assert room.match.view(0)["hands"] == [13] * 4 and type(room.match.view(1)["hands"][1]) is list
    drain(ann)
    want(room, ann, "bid", n=4)
    assert drain(ann)[-1]["t"] == "redo", "only nil goes blind"
    want(room, ann, "look")
    msg = [m for m in drain(ann) if m["t"] == "spades"][-1]
    assert sorted(msg["view"]["hands"][0]) == game.hands[0]
    assert [m for m in drain(bo) if m["t"] == "spades"][-1]["view"]["hands"][0] == 13
    want(room, ann, "bid", n=0, blind=True)
    assert game.bids[0] is None, "too late now"
    want(room, ann, "bid", n=0)
    assert game.bids[0] == 0 and not game.blind[0]


def test_nobody_can_cheat(still):
    room, (ann, bo, cy, di) = full(still, "Ann", "Bo", "Cy", "Di")
    game = room.match.game
    assert game.dealer == 0 and game.current == 1, "whoever made the game deals, and the next one bids"

    def wrong(who, do, **msg):
        before = [json.dumps(room.match.view(p)) for p in range(4)], room.match.step
        drain(who)
        want(room, who, do, **msg)
        assert ([json.dumps(room.match.view(p)) for p in range(4)], room.match.step) == before, (do, msg)
        assert drain(who)[-1]["t"] == "redo"
    wrong(ann, "bid", n=3)
    for n in (-1, 14, None, "3", True, 2.0, [3]):
        wrong(bo, "bid", n=n)
    wrong(bo, "bid", n=0, blind=True)
    for do in ("look", "next", "deal", "count", "tick", "dealt", "__init__", None, ["play"]):
        wrong(bo, do)
    wrong(bo, "play", card=game.hands[1][0])
    bid_all(room, 3, 3, 3, 3)
    wrong(bo, "bid", n=5)
    spade = next(c for c in game.hands[1] if G.suit(c) == G.SPADES)
    wrong(bo, "play", card=spade)
    for card in (game.hands[2][0], -1, 52, 54, 99, None, "3", True, [3]):
        wrong(bo, "play", card=card)
    wrong(cy, "play", card=game.hands[2][0])
    want(room, bo, "play", card=game.legal()[0])
    assert game.current == 2 and len(game.trick) == 1
    old = room.match.step
    cy.say(t="want", g=room.game_no + 1, do="play", card=game.legal()[0])
    assert room.match.step == old, "from another game"


def test_computers_fill_the_table_and_partners_stay_together(still):
    room, guests = full(still, "Ann", "Bo", "Cy", start=False)
    ann, bo, cy = guests
    bo.say(t="start")
    assert room.match is None
    ann.say(t="start")
    assert [s.name for s in room.seats] == ["Ann", "Bo", "Cy", "Computer"] and room.full
    room.match.game.winner = 0
    bo.say(t="leave")
    ann.say(t="start")
    assert [s.key is None for s in room.seats] == [False, True, False, True], "Ann and Cy still play together"
    assert room.seats[2].name == "Cy" and len({s.name for s in room.seats}) == 4 and room.match.game.winner is None
    alone, (di,) = full(still, "Di")
    assert len(alone.match.game.hands) == 4


def test_friends_can_play_together(still):
    def sides(guest):
        msg = guest.last("lobby")
        names = [msg["players"][i][0] if i >= 0 else "-" for i in msg["order"]]
        return {frozenset(names[::2]), frozenset(names[1::2])}
    ann, bo, cy, di = guests = [Guest(still, n) for n in ("Ann", "Bo", "Cy", "Di")]
    for g in guests:
        g.person.games.add("spades")
    ann.say(t="create", game="spades", rules={})
    room = ann.person.room
    bo.say(t="join", room=room.id)
    assert sides(ann) == sides(bo) == {frozenset(("Ann", "Bo")), frozenset("-")}, "the first friend is the partner"
    bo.say(t="swap")
    assert {"Ann", "Bo"} in sides(ann), "only whoever runs it"
    ann.say(t="swap")
    assert sides(bo) == {frozenset(("Ann", "-")), frozenset(("Bo", "-"))}, "or they play against each other"
    ann.say(t="swap")
    assert {"Ann", "Bo"} in sides(bo)
    ann.say(t="start")
    assert [s.name for s in room.seats[::2]] == ["Ann", "Bo"] and all(s.cpu for s in room.seats[1::2])
    assert "order" not in ann.last("start") and ann.last("start")["you"] == 0 and bo.last("start")["you"] == 2
    ann.say(t="stop")
    assert {"Ann", "Bo"} in sides(ann) and len(room.seats) == 4, "and again after the game"
    for _ in range(2):
        ann.say(t="kick", seat=next(i for i, s in enumerate(room.seats) if s.cpu))
    cy.say(t="join", room=room.id)
    assert sides(ann) == {frozenset(("Ann", "Bo")), frozenset(("Cy", "-"))}
    seen = []
    for _ in range(3):
        ann.say(t="swap")
        seen.append(next(set(s) - {"Ann"} for s in sides(ann) if "Ann" in s))
    assert sorted(map(list, seen)) == [["-"], ["Bo"], ["Cy"]]
    while {"Ann", "Cy"} not in sides(ann):
        ann.say(t="swap")
    di.say(t="join", room=room.id)
    assert {"Ann", "Cy"} in sides(di) and room.full and room.seats[2].name == "Cy", "older versions go by the seats"
    bo.say(t="leave")
    assert {"Ann", "Cy"} in sides(di)
    cy.say(t="leave")
    assert {"Ann", "Di"} in sides(di), "their partner has gone"
    ann.say(t="leave")
    di.say(t="start")
    assert room.match and room.seats[0].name == "Di" and len(room.seats) == 4


@pytest.mark.parametrize("game", ["rummy", "holdem", "domino", "spades"])
def test_what_is_sent_shows_one_moment(still, game):
    """Messages wait until they can be sent. The game going on meanwhile does not change them."""
    ann = Guest(still, "Ann")
    ann.person.games.add(game)
    ann.say(t="create", game=game, rules={})
    for _ in range(3):
        ann.say(t="computer")
    ann.say(t="start")
    room = ann.person.room
    for msg in (ann.last("start")["view"], room.view(0), room.view(None, True)):
        parts = [msg]
        while parts:
            part = parts.pop()
            parts += part.values() if isinstance(part, dict) else part if isinstance(part, (list, tuple)) else ()
            if isinstance(part, list):
                part.append("x")
    assert '"x"' not in json.dumps(room.match.view(0, True))


def test_who_fits_at_the_table(still):
    room, guests = full(still, "Ann", "Bo", "Cy", "Di", start=False)
    guests[0].say(t="computer")
    assert len(room.seats) == 4 and room.full
    ed = Guest(still, "Ed")
    ed.say(t="join", room=room.id)
    assert "too old" in ed.last("out")["why"]
    ed.person.games.add("spades")
    ed.say(t="join", room=room.id)
    assert "full" in ed.last("out")["why"]
    mates = []
    for _ in range(3):
        guests[1].say(t="swap")                         # only whoever runs it
        mates.append(room.seats[2].name)
        guests[0].say(t="swap")
    assert sorted(mates) == ["Bo", "Cy", "Di"] and [s.name for s in room.seats] == ["Ann", "Bo", "Cy", "Di"]


@pytest.mark.parametrize("people, won", [(("Ann",), ["Ann"]), (("Ann", "Bo", "Cy"), ["Ann", "Cy"]), (("Ann", "Bo", "Cy", "Di"), [])])
def test_partners_win_the_set_together(still, people, won):
    """If there was a computer among those they beat."""
    room, _ = full(still, *people, level="hard")
    got = []
    room.win = lambda person, game, level: got.append((person.name, game, level))
    room.match.game.winner = 0
    room.settle()
    room.settle()
    assert got == [(name, "spades", "hard") for name in won]


def test_rules_from_others():
    assert net.read_any("spades", {"target": 10 ** 9, "level": [], "jokers": "yes"}) == SM.SpadesRules(10_000, "easy", False)
    assert net.read_any("spades", {"target": 3, "level": "hard", "jokers": True}) == SM.SpadesRules(50, "hard", True)
    assert net.most_players("spades", SM.SpadesRules()) == 4


def test_a_view_that_makes_no_sense(still):
    room, _ = full(still, "Ann", "Bo", "Cy", "Di")
    bid_all(room, 3, 3, 0, 3)
    game = room.match.game
    for _ in range(6):
        game.play(game.legal()[0])
    good = json.loads(json.dumps(room.match.view(0, True)))
    names = ["Ann", "Bo", "Cy", "Di"]
    SM.Seen(names, room.rules, 0).take_in(good, fresh=True)
    for change in ({"hands": [1] * 4}, {"hands": [[54], 2, 2, 2]}, {"hands": [[1, 1], 2, 2, 2]}, {"hands": [[1], [2], 2, 2]}, {"now": 4},
                   {"dealer": -1}, {"phase": "x"}, {"phase": "over"}, {"phase": "bid"}, {"bids": [1, 2, 3]}, {"bids": [1, 2, 3, 14]},
                   {"trick": [[0, 5], [2, 6]]}, {"trick": [[0, 54]]}, {"tricks": [[[0, 1]]]}, {"totals": [1]}, {"bags": [1, 10]},
                   {"winner": 2}, {"won": [1, 2]}, {"rounds": [[{}]]}, {"rounds": [[]]}):
        with pytest.raises((ValueError, TypeError, KeyError)):
            SM.Seen(names, room.rules, 0).take_in({**good, **change}, fresh=True)
    with pytest.raises(ValueError):
        SM.Seen(names[:3], room.rules, 0)


# ---- the real app through the real server -----------------------------------------------------
@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(SM, "PACE", dict.fromkeys(SM.PACE, .01))
    monkeypatch.setattr(S, "TALK", (10_000, 1000))       # nobody plays this fast


def spades(world, place, names=("Ann", "Bo"), **options):  # noqa: F811
    def make():
        app = world()
        app.settings.game = "spades"
        app.settings.spades.update({"target": 100, **options})
        return app
    apps = connect(None, place, names, make=make)
    assert apps[0].scene.enough and len(apps[0].scene.sides) == 2
    apps[0].scene.wire.say(t="start")
    until(lambda: all(isinstance(a.scene, T.SpadesTable) for a in apps), *apps)
    return apps


def act(app, rng):
    """Whoever sits here plays as a computer would, by the table's own ways."""
    s = app.scene
    if not isinstance(s, T.SpadesTable):
        return
    if s.mode == "over" and s.decides and not s.game.winners and s.asked <= 0:
        s.next_hand()
    elif s.mine:
        if s.game.phase == G.PLAY:
            s.act_play(AI.choose(s.game, rng, AI.EASY))
        elif s.game.may_blind(s.ME):
            s.act_bid(0, True) if rng.random() < .3 else s.act_look()
        else:
            s.act_bid(AI.choose_bid(s.game, rng, AI.EASY))


def same(apps, place):  # noqa: F811
    """Every device shows what the server has, and no more."""
    game = place.room.match.game
    for a in apps:
        s, seen = a.scene, a.scene.game
        for k in ("bids", "blind", "looked", "won", "totals", "bags", "trick", "tricks", "current", "dealer", "phase", "broken", "winners"):
            assert getattr(seen, k) == getattr(game, k), k
        assert [len(h) for h in seen.hands] == [len(h) for h in game.hands]
        for p, h in enumerate(seen.hands):
            assert h == game.hands[p] if p == s.ME and game.looked[p] else all(c >= 54 for c in h)
        held = [c for h in seen.hands for c in h]
        assert len(set(held)) == len(held) and {*held, *(c for _, c in seen.trick)} <= set(s.sprites)


def play(apps, stop, seconds=50):
    rng = random.Random(5)

    def go():
        for a in apps:
            act(a, rng)
        return stop()
    until(go, *apps, seconds=seconds, dt=.3)


@pytest.mark.parametrize("names, options", [(("Ann",), {"level": "hard"}), (("Ann", "Bo"), {"jokers": True}), (("Ann", "Bo", "Cy", "Di"), {})])
def test_whole_games(world, place, quick, names, options):  # noqa: F811
    apps = spades(world, place, names, **options)
    tables = [a.scene for a in apps]
    assert [s.ME for s in tables] == [0, 2, 1, 3][:len(names)] and all(s.seen for s in tables)
    play(apps, lambda: all(a.scene.mode == "over" and a.scene.game.winners for a in apps))
    time.sleep(.1)
    tick(*apps)
    same(apps, place)
    assert all(s.game.rounds == place.room.match.game.rounds for s in tables)
    assert tables[0].leave_label == "Back to room"
    tables[0].play_again()
    until(lambda: all(a.scene not in tables and isinstance(a.scene, T.SpadesTable) for a in apps), *apps)
    apps[0].scene.end_for_all()
    until(lambda: all(hasattr(a.scene, "where") and a.scene.where == "room" for a in apps), *apps)
    assert ("with jokers" in apps[0].scene.about) == bool(options.get("jokers"))
    apps[0].overlay = "scoring"
    tick(apps[0])


def test_looking_at_my_cards(world, place, quick):  # noqa: F811
    """They stay face down until I ask for them, and then turn over where they lie."""
    apps = spades(world, place)
    ann = apps[0]
    match = place.room.match
    match.ready = float("inf")
    match.game.totals, match.game.dealer = [0, 150], 2
    match.game.deal()
    for a in apps:
        a.scene.wire.say(t="again")
    until(lambda: all(a.scene.game.totals == [0, 150] for a in apps), *apps)
    s = ann.scene
    until(lambda: s.bidding, *apps)
    assert not s.seen and all(c >= 54 for c in s.game.hands[0])
    assert not apps[1].scene.seen, "their partner is as far behind"
    same(apps, place)
    s.act_look()
    until(lambda: s.seen, *apps)
    for _ in range(40):
        tick(*apps, dt=.05)
    same(apps, place)
    hand = s.sorted_hand()
    assert hand == sorted(hand, key=lambda c: (s.order.index(G.suit(c)), -G.height(c))) and all(s.sprites[c].face == 1 for c in hand)
    suits = {G.suit(c) for c in hand}
    assert (s.order[0] == G.SPADES) == (G.CLUBS in suits)


@pytest.mark.parametrize("over", [False, True])
def test_coming_back_and_looking_on(world, place, quick, over):  # noqa: F811
    cy = world()                                # before the others sign in, as they share a folder here
    apps = spades(world, place, ("Ann", "Bo"), target=2000)
    ann, bo = apps
    play(apps, lambda: (place.room.match.game.phase == G.OVER) if over else len(place.room.match.game.tricks) > 3 and place.room.match.game.trick)
    enter(cy, place, "Cy")
    until(lambda: cy.scene.where == "hall" and cy.scene.wire.rooms, *apps, cy)
    cy.scene.wire.watch(cy.scene.wire.rooms[0]["room"])
    until(lambda: isinstance(cy.scene, T.SpadesTable), *apps, cy)
    place.room.match.ready = float("inf")
    time.sleep(.1)
    tick(*apps, cy)
    assert cy.scene.ME == -1 and not cy.scene.mine and cy.scene.hand_spots() == []
    same([*apps, cy], place)
    bo.scene.quit_game()
    until(lambda: bo.scene.where == "hall" and bo.scene.wire.rooms and bo.scene.wire.rooms[0]["mine"], *apps, cy)
    place.room.match.ready = float("inf")
    bo.scene.wire.join(bo.scene.wire.rooms[0]["room"])
    until(lambda: isinstance(bo.scene, T.SpadesTable), *apps, cy)
    same([ann, bo, cy], place)
    assert ann.scene.note(1) == ("partner" if ann.scene.game.partner(0) == 1 else ann.scene.note(1)) != "away"
    cy.scene.quit_game()
    until(lambda: getattr(cy.scene, "where", "") == "hall", *apps, cy)


def test_thrown_out_and_straight_back(world, place, quick):  # noqa: F811
    """Losing the line in the middle of a game, again and again, changes nothing about it."""
    apps = spades(world, place, target=50)
    tables, cuts = [a.scene for a in apps], [8, 20, 21, 50]

    def cut():
        """Nothing more is heard from them on this line."""
        if cuts and place.room.match.step > cuts[0]:
            cuts.pop(0)
            for person in list(place.server.people):
                place.loop.call_soon_threadsafe(setattr, person, "lost", True)
    play(apps, lambda: cut() or all(isinstance(a.scene, T.SpadesTable) and a.scene.mode == "over" and a.scene.game.winners for a in apps))
    assert any(a.scene not in tables for a in apps), "it did happen"
    assert not cuts
    same(apps, place)


def test_choosing_spades_in_the_lobby(world, place, monkeypatch):  # noqa: F811
    app = world()
    enter(app, place, "Ann")
    until(lambda: app.scene.where == "hall", app)
    app.scene.choose_game()
    app.settings.game = "spades"
    tick(app)
    assert [g[0] for g in app.scene.games] == ["dice", "rummy", "holdem", "domino", "spades"]
    from tenthousand import home
    monkeypatch.setattr(home, "TRIAL", False)
    monkeypatch.setattr(app.ui.skins, "soon", lambda game: game == "spades")
    assert app.scene.game == "dice" and len(app.scene.games) == 4, "the server keeps it closed"
    monkeypatch.setattr(app.ui.skins, "soon", lambda game: False)
    app.settings.spades.update(target=300, jokers=True)
    app.scene.new_game()
    until(lambda: app.scene.where == "room", app)
    assert app.scene.wire.game == "spades" and app.scene.wire.rules == SM.SpadesRules(300, app.settings.spades["level"], True)
    assert app.scene.sides == ["Ann and a computer", "a computer and a computer"] and app.scene.enough
    tick(app, click=(1100, 745))                # start
    until(lambda: isinstance(app.scene, T.SpadesTable), app)
