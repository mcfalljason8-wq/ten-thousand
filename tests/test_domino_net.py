"""Dominoes over the internet: what the server allows and tells, and whole games through it."""
import json
import random
import time

import pytest

from tenthousand import domino as D
from tenthousand import domino_ai as AI
from tenthousand import domino_match as DM
from tenthousand import domino_table as T
from tenthousand import net
from tenthousand import server as S
from tests.test_domino import t
from tests.test_net import connect, enter, place, tick, until, world  # noqa: F401
from tests.test_rummy_net import drain
from tests.test_server import Guest
from tests.test_server import place as still  # noqa: F401  (a server without a network, and with its own clock)


def full(server, *names, computers=0, start=True, **rules):
    guests = [Guest(server, n) for n in names]
    for g in guests:
        g.person.games.add("domino")
    guests[0].say(t="create", game="domino", rules=rules)
    room = next(reversed(server.rooms.values()))
    for g in guests[1:]:
        g.say(t="join", room=room.id)
    for _ in range(computers):
        guests[0].say(t="computer")
    if start:
        guests[0].say(t="start")
    return room, guests


def set_up(match, *hands, yard=(), now=0):
    """Hands like [(6, 6), (1, 2)]; the first one starts."""
    g = match.game
    g.hands, g.yard, g.current, g.starter = [[t(*x) for x in h] for h in hands], [t(*x) for x in yard], now, now
    g.opener = max(x for x in g.hands[now] if D.is_double(x))


def want(room, guest, do, **what):
    guest.say(t="want", g=room.game_no, do=do, **what)


@pytest.mark.parametrize("kind, muggins", [("draw", False), ("cross", False), ("threes", True), ("fives", True)])
def test_nobody_is_told_what_they_should_not_know(still, kind, muggins):
    room, (ann, bo) = full(still, "Ann", "Bo", computers=1, kind=kind, target=60, muggins=muggins)
    match, rng, seen = room.match, random.Random(3), set()
    for _ in range(9000):
        still.clock.now += .1
        room.tick()
        for g, seat in ((ann, 0), (bo, 1)):
            for msg in drain(g):
                if msg["t"] not in ("start", "domino"):
                    continue
                view, ev = msg["view"], msg.get("ev", {})
                seen.add(ev.get("do"))
                assert type(view["yard"]) is int
                if view["phase"] != D.OVER:
                    assert all(type(h) is int for k, h in enumerate(view["hands"]) if k != seat)
                    assert (view["opener"] is None) == (kind in ("fives", "threes")), "that would give a tile away"
                assert "tile" not in ev or ev["do"] == "play"
                assert not muggins or ev.get("do") != "play" or ev["points"] == 0, "nobody says that there is something to count"
        game = match.game
        if game.winners:
            break
        if game.phase == D.OVER:
            want(room, ann, "next")
        elif game.current < 2 and still.clock.now > match.ready:
            who = (ann, bo)[game.current]
            move = AI.choose(game, rng, AI.HARD)
            want(room, who, "play", tile=move[0], side=move[1]) if move else want(room, who, "draw", i=0) if game.can_draw else want(room, who, "knock")
            if rng.random() < .5:
                want(room, who, "call")
    assert match.over and {"play", "draw", "next"} <= seen and (not muggins or "call" in seen)


def test_nobody_can_cheat(still):
    room, (ann, bo) = full(still, "Ann", "Bo", kind="draw")
    set_up(room.match, [(6, 6), (1, 2), (3, 3)], [(5, 5), (4, 4)], yard=[(0, 0), (6, 1)])

    def wrong(who, do, **msg):
        before = json.dumps(room.match.view(0)), json.dumps(room.match.view(1)), room.match.step
        drain(who)
        want(room, who, do, **msg)
        assert (json.dumps(room.match.view(0)), json.dumps(room.match.view(1)), room.match.step) == before, (do, msg)
        assert drain(who)[-1]["t"] == "redo"
    wrong(bo, "play", tile=t(5, 5), side="left")
    for tile in (t(3, 3), t(5, 5), 28, 99, -1, None, "27", True, [27], 1.0):
        wrong(ann, "play", tile=tile, side="right")
    for side in ("up", None, 1, "", ["right"], "ends"):
        wrong(ann, "play", tile=t(6, 6), side=side)
    for do in ("draw", "knock", "call", "next", "deal", "notice", "tick", "__init__", None, ["draw"]):
        wrong(ann, do)
    want(room, ann, "play", tile=t(6, 6), side="right")
    assert room.match.game.current == 1
    wrong(ann, "draw")
    wrong(bo, "knock")
    want(room, bo, "draw", i=99)
    assert room.match.game.hands[1][-1] == t(6, 1) and not room.match.game.can_draw
    wrong(bo, "draw", i=0)
    old = room.match.step
    bo.say(t="want", g=room.game_no + 1, do="play", tile=t(6, 1), side="right")
    assert room.match.step == old, "from another game"


def test_muggins_goes_to_the_first_who_calls(still):
    room, (ann, bo, cy) = full(still, "Ann", "Bo", "Cy", kind="fives", muggins=True)
    game = room.match.game
    set_up(room.match, [(5, 5), (0, 1), (2, 2)], [(5, 0), (1, 1)], [(3, 3), (4, 4)])
    want(room, ann, "play", tile=t(5, 5), side="right")     # 10 on the table
    want(room, bo, "call")
    assert game.totals == [0, 0, 0], "first it is Ann's turn to count"
    want(room, bo, "play", tile=t(5, 0), side="right")      # and 10 again
    want(room, cy, "call")
    want(room, ann, "call")
    want(room, bo, "call")
    assert game.totals == [0, 10, 10]
    calls = [m["ev"] for m in drain(ann) if m["t"] == "domino" and m["ev"]["do"] == "call"]
    assert [(e["who"], e["whose"], e["points"]) for e in calls] == [(2, 0, 10), (1, 1, 10)]


def test_computers_count_too(still):
    counted = 0
    for seed in range(6):
        room, (ann,) = full(still, f"Ann{seed}", computers=2, kind="fives", muggins=True, level="hard")
        set_up(room.match, [(5, 5), (0, 1)], [(5, 0), (1, 1)], [(3, 3), (4, 4)])
        room.match.ready = still.clock()
        want(room, ann, "play", tile=t(5, 5), side="right")
        for _ in range(80):
            still.clock.now += .1
            room.tick()
        counted += sum(room.match.game.scored) > 0
        assert all(isinstance(m["ev"]["points"], int) for m in drain(ann) if m["t"] == "domino" and m["ev"]["do"] == "call")
    assert counted >= 5


def test_who_fits_at_the_table(still):
    room, (ann,) = full(still, "Ann", kind="fives", start=False, computers=5)
    assert len(room.seats) == 4 and room.full
    bo = Guest(still, "Bo")
    bo.person.games.add("domino")
    still.refresh()
    bo.say(t="join", room=room.id)
    assert "full" in bo.last("out")["why"] and not next(r for r in bo.last("hall")["rooms"] if r["room"] == room.id)["open"]
    ann.say(t="rules", rules={"kind": "draw"})
    ann.say(t="computer")
    assert len(room.seats) == 5
    ann.say(t="rules", rules={"kind": "fives"})
    assert room.rules.kind == "draw", "there are five of them now"
    ann.say(t="start")
    assert len(room.match.game.hands) == 5
    old = Guest(still, "Old")
    old.say(t="join", room=room.id)
    assert "too old" in old.last("out")["why"]


def test_changing_partners(still):
    room, guests = full(still, "Ann", "Bo", "Cy", "Di", kind="draw", partners=True, start=False)
    mates = []
    for _ in range(3):
        guests[1].say(t="swap")
        mates.append(room.seats[2].name)
        guests[0].say(t="swap")
    assert sorted(mates) == ["Bo", "Cy", "Di"] and [s.name for s in room.seats] == ["Ann", "Bo", "Cy", "Di"]
    guests[0].say(t="start")
    guests[0].say(t="swap")
    assert room.match.game.sides == [[0, 2], [1, 3]] and room.seats[1].name == "Bo"


def test_rules_from_others():
    r = net.read_any("domino", {"kind": "chess", "target": 10 ** 9, "level": [], "partners": 1, "muggins": "yes", "colors": [[1, 2, 3], "x"]})
    assert r == DM.DominoRules("fives", 10_000, "easy", False, False, ((1, 2, 3), *DM.CLASSIC[1:]))
    assert net.read_any("domino", {"colors": 5}).colors == DM.CLASSIC
    assert all(game in net.REWARDED for game, _ in net.SETS.values()) and len(net.SETS) == 15


def test_a_view_that_makes_no_sense(still):
    room, _ = full(still, "Ann", "Bo", kind="draw")
    set_up(room.match, [(6, 6), (1, 2)], [(5, 5), (6, 4)])
    room.match.game.play(t(6, 6), "right")
    good = json.loads(json.dumps(room.match.view(0)))
    DM.Seen(["Ann", "Bo"], room.rules, 0).take_in(good, fresh=True)
    for change in ({"hands": [1, 1]}, {"hands": [[28], 2]}, {"yard": -1}, {"line": [[27, 6, 5]]}, {"now": 2}, {"phase": "x"}, {"phase": "over"},
                   {"totals": [1]}, {"spinner": 3}, {"up": [[27, 6, 6]]}, {"last": 40}, {"root": 5}):
        with pytest.raises((ValueError, TypeError)):
            DM.Seen(["Ann", "Bo"], room.rules, 0).take_in({**good, **change}, fresh=True)


# ---- the real app through the real server -----------------------------------------------------
@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(DM, "PACE", dict.fromkeys(DM.PACE, .01))
    monkeypatch.setattr(S, "TALK", (10_000, 1000))       # nobody plays this fast


def dominoes(world, place, names=("Ann", "Bo"), computers=0, tiles=None, **options):  # noqa: F811
    def make():
        app = world()
        app.settings.game = "domino"
        app.settings.domino.update({"target": 60, **options})
        return app
    apps = [make() for _ in names]
    if tiles:
        apps[0].settings.tiles[2:] = tiles
    left = iter(apps)
    apps = connect(None, place, names, computers=computers, make=lambda: next(left))
    apps[0].scene.wire.say(t="start")
    until(lambda: all(isinstance(a.scene, T.DominoTable) for a in apps), *apps)
    return apps


def act(app, rng):
    """Whoever sits here plays as a computer would, by the table's own ways."""
    s = app.scene
    if not isinstance(s, T.DominoTable):
        return
    if s.mode == "over" and s.decides and not s.game.winners and s.asked <= 0:
        s.next_hand()
    elif s.mine:
        move = AI.choose(s.game, rng, AI.EASY)
        s.act_play(*move) if move else s.main_button()[2]()
        if s.game.muggins and rng.random() < .5:
            s.act_call(s.ME)


def same(apps, place):  # noqa: F811
    """Every device shows what the server has, and no more."""
    game = place.room.match.game
    for a in apps:
        s = a.scene
        seen = s.game
        assert (seen.line, seen.up, seen.down, seen.spinner, seen.root) == (game.line, game.up, game.down, game.spinner, game.root)
        assert seen.totals == game.totals and seen.ends == game.ends and seen.count == game.count
        assert s.ME < 0 or seen.hands[s.ME] == game.hands[s.ME]
        assert [len(h) for h in seen.hands] == [len(h) for h in game.hands] and len(seen.yard) == len(game.yard)
        assert all(x >= 28 for x in seen.yard)
        if game.phase != D.OVER:
            assert all(x >= 28 for k, h in enumerate(seen.hands) if k != s.ME for x in h)
        everything = [*seen.yard, *(x for h in seen.hands for x in h), *(p[0] for p in (*seen.line, *seen.up, *seen.down))]
        assert len(set(everything)) == len(everything) == 28 and set(everything) <= set(s.sprites)


def play(apps, stop, seconds=50):
    rng = random.Random(5)

    def go():
        for a in apps:
            act(a, rng)
        return stop()
    until(go, *apps, seconds=seconds, dt=.3)


@pytest.mark.parametrize("names, computers, options", [
    (("Ann", "Bo"), 0, {"kind": "draw"}), (("Ann", "Bo"), 2, {"kind": "fives", "partners": True}), (("Ann", "Bo", "Cy"), 2, {"kind": "block"}),
    (("Ann", "Bo"), 1, {"kind": "threes", "muggins": True}), (("Ann",), 1, {"kind": "cross", "target": 30})])
def test_whole_games(world, place, quick, names, computers, options):  # noqa: F811
    apps = dominoes(world, place, names, computers, **options)
    tables = [a.scene for a in apps]
    assert [s.ME for s in tables] == list(range(len(names)))
    play(apps, lambda: all(a.scene.mode == "over" and a.scene.game.winners for a in apps))
    time.sleep(.1)
    tick(*apps)
    same(apps, place)
    assert all(s.game.rounds == place.room.match.game.rounds and s.game.winners == place.room.match.game.winners for s in tables)
    assert tables[0].leave_label == "Back to room"
    tables[0].play_again()
    until(lambda: all(a.scene not in tables and isinstance(a.scene, T.DominoTable) for a in apps), *apps)
    apps[0].scene.end_for_all()
    until(lambda: all(hasattr(a.scene, "where") and a.scene.where == "room" for a in apps), *apps)
    assert D.KINDS[options["kind"]].name in apps[0].scene.about
    apps[0].overlay = "scoring"
    tick(apps[0])


def test_the_set_of_whoever_opened_the_room(world, place, quick):  # noqa: F811
    mine = [(20, 30, 40), (250, 250, 250), (90, 10, 120)]
    apps = dominoes(world, place, tiles=mine)
    assert all([tuple(c) for c in a.scene.bones.paint] == mine for a in apps)
    assert all(tuple(map(tuple, e.paint[1])) == tuple(mine) for a in apps for e in a.scene.entries)


@pytest.mark.parametrize("over", [False, True])
def test_coming_back_and_looking_on(world, place, quick, over):  # noqa: F811
    cy = world()                                # before the others sign in, as they share a folder here
    apps = dominoes(world, place, ("Ann", "Bo"), 1, kind="fives", target=500)
    ann, bo = apps
    play(apps, lambda: (place.room.match.game.phase == D.OVER) if over else len(place.room.match.game.line) > 3)
    enter(cy, place, "Cy")
    until(lambda: cy.scene.where == "hall" and cy.scene.wire.rooms, *apps, cy)
    cy.scene.wire.watch(cy.scene.wire.rooms[0]["room"])
    until(lambda: isinstance(cy.scene, T.DominoTable), *apps, cy)
    place.room.match.ready = float("inf")
    time.sleep(.1)
    tick(*apps, cy)
    assert cy.scene.ME == -1 and len(cy.scene.plates()) == 3 and cy.scene.main_button()[0] == "Stop watching"
    same([*apps, cy], place)
    bo.scene.quit_game()
    until(lambda: bo.scene.where == "hall" and bo.scene.wire.rooms and bo.scene.wire.rooms[0]["mine"], *apps, cy)
    place.room.match.ready = float("inf")
    bo.scene.wire.join(bo.scene.wire.rooms[0]["room"])
    until(lambda: isinstance(bo.scene, T.DominoTable), *apps, cy)
    same([ann, bo, cy], place)
    cy.scene.main_button()[2]()
    until(lambda: getattr(cy.scene, "where", "") == "hall", *apps, cy)


def test_thrown_out_and_straight_back(world, place, quick, monkeypatch):  # noqa: F811
    """Losing the line in the middle of a game, again and again, changes nothing about it."""
    monkeypatch.setattr(S, "TALK", (8, 4))
    apps = dominoes(world, place, kind="fives")
    tables = [a.scene for a in apps]
    play(apps, lambda: all(isinstance(a.scene, T.DominoTable) and a.scene.mode == "over" and a.scene.game.winners for a in apps))
    assert any(a.scene not in tables for a in apps), "it did happen"
    same(apps, place)
