"""Several copies of the real app playing each other through the real server on this PC."""
import asyncio
import os
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
import pygame
import pytest

from tenthousand import app as A
from tenthousand import net
from tenthousand import server as S
from tenthousand.lobby import Lobby
from tenthousand.match import Match
from tenthousand.rules import Rules

CODE = "maple-otter-river-1234"


class Place:
    """The server in a thread of its own."""
    def __init__(self, port=0, accounts=None):
        self.accounts = accounts
        self.loop, self.ready = asyncio.new_event_loop(), threading.Event()
        self.thread = threading.Thread(target=self.loop.run_until_complete, args=(self.run(port),), daemon=True)
        self.thread.start()
        assert self.ready.wait(5)

    async def run(self, port):
        self.server, self.over = S.Server(CODE, accounts=self.accounts), asyncio.Event()
        async with self.server.run("127.0.0.1", port) as self.port:
            self.ready.set()
            await self.over.wait()

    def close(self):
        self.loop.call_soon_threadsafe(self.over.set)
        self.thread.join(5)

    @property
    def room(self):
        return next(iter(self.server.rooms.values()))


@pytest.fixture
def place(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "PACE", dict.fromkeys(S.PACE, .02))
    monkeypatch.setattr(S, "TALK", (100_000, 15))       # whole games in seconds: nobody really plays that fast
    made = Place(accounts=tmp_path / "accounts.json")
    yield made
    made.close()


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Makes apps, each with its own settings; draws no dice so that whole games run quickly."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(A.dice3d, "render", lambda r, side, **k: pygame.Surface((4, 4)))
    apps = []

    def new():
        a = A.App((320, 200))
        for other in apps:
            other.ui.resize(pygame.display.get_surface())
        apps.append(a)
        return a
    yield new
    for a in apps:
        a.close()


def tick(*apps, dt=.05, keys=(), typed="", click=None):
    for a in apps:
        a.ui.click, a.ui.mouse, a.ui.keys, a.ui.typed = click, click or (-1, -1), list(keys), typed
        a.frame(dt)


def until(check, *apps, seconds=8, dt=.05):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "timed out: " + "; ".join(
            f"{type(s).__name__} step={getattr(s, 'step', '')} mode={getattr(s, 'mode', '')} "
            f"seat={getattr(s, 'seat', '')} note={getattr(s, 'message', '')}" for s in (a.scene for a in apps))
        tick(*apps, dt=dt)
        time.sleep(.001)


def enter(app, place, name, code=CODE):
    """Sign in with an account made for this, or make it."""
    cfg = app.settings
    cfg.server, cfg.code, cfg.user = f"127.0.0.1:{place.port}", code, name
    app.go_lobby()
    app.scene.new = name.casefold() not in place.server.accounts.people
    app.scene.password = "pass of " + name
    app.scene.sign_in()
    return app.scene


def connect(world, place, names=("Ann", "Bo"), rules=Rules(), computers=0, make=None):
    """Everyone in one room; the first runs it."""
    apps = [(make or world)() for _ in names]
    for a, name in zip(apps, names):
        a.settings.rules = rules
        enter(a, place, name)
        until(lambda: a.scene.where == "hall", *apps[:apps.index(a) + 1])
        if a is apps[0]:
            a.scene.new_game()
        else:
            until(lambda: a.scene.wire.rooms, a)
            a.scene.wire.join(a.scene.wire.rooms[0]["room"])
        until(lambda: a.scene.where == "room", *apps[:apps.index(a) + 1])
    for _ in range(computers):
        apps[0].scene.add_computer()
    until(lambda: all(len(a.scene.wire.players) == len(names) + computers for a in apps), *apps)
    return apps


def begin(apps):
    apps[0].scene.wire.say(t="start")
    until(lambda: all(isinstance(a.scene, A.Table) for a in apps), *apps)
    return [a.scene for a in apps]


def act(table):
    """Play a sensible move for whoever sits at this PC."""
    if table.asked:
        return
    if table.mode == "off_wait":
        table.throw_mine()
    elif table.human and table.mode == "ready":
        table.do("roll")
    elif table.human and table.mode == "choose":
        table.pick_best()
        game = table.game
        points = game.turn_points + game.score_of(table.selected).points
        if game.straight_chance() and random.random() < .5:
            table.do("chase")
        else:
            table.do("bank" if points >= 500 and game.can_bank(points) else "keep", table.selected)


def throw_all(apps):
    """The roll-off, until someone's turn begins."""
    def step():
        for a in apps:
            a.scene.throw_mine()
        return all(a.scene.mode == "ready" for a in apps)
    until(step, *apps, seconds=20)


def state(table):
    g = table.game
    return [(p.name, p.total, p.history) for p in g.players], g.final_by


def play(apps, stop, seconds=50, dt=.05):
    def step():
        for a in apps:
            if isinstance(a.scene, A.Table):
                act(a.scene)
        return stop()
    until(step, *apps, seconds=seconds, dt=dt)


def over(apps):
    return all(isinstance(a.scene, A.Table) and a.scene.mode == "over" for a in apps)


def no_drawing(monkeypatch):
    monkeypatch.setattr(A.Table, "draw", lambda self: None)     # drawn games are tested elsewhere
    monkeypatch.setattr(A.Table, "draw_result", lambda self, dt: None)


@pytest.mark.parametrize("names,computers", [(("Ann", "Bo"), 0), (("Ann", "Bo", "Cy"), 1)])
def test_whole_games(world, place, monkeypatch, names, computers):
    random.seed(3)
    no_drawing(monkeypatch)
    apps = connect(world, place, names, Rules(house=True, opening_score=600), computers)
    wire = apps[1].scene.wire
    assert [p[0] for p in wire.players] == ["Ann", "Bo", "Cy", "Computer"][:len(names) + computers]
    assert wire.rules.opening_score == 600 and wire.you == 1 and not wire.runs and wire.runner == "Ann"
    begin(apps)
    play(apps, lambda: over(apps), dt=.2)
    tables = [a.scene for a in apps]
    assert all(state(t) == state(tables[0]) for t in tables) and tables[0].game.leader_total >= 10_000
    assert tables[0].decides and not tables[1].decides
    tables[0].play_again()
    until(lambda: all(a.scene not in tables for a in apps), *apps)
    assert all(isinstance(a.scene, A.Table) and a.scene.mode != "over" for a in apps)
    apps[0].scene.end_for_all()
    until(lambda: all(isinstance(a.scene, Lobby) and a.scene.where == "room" for a in apps), *apps)


def test_each_throws_their_own_die(world, place, monkeypatch):
    monkeypatch.setitem(S.PACE, "rolloff", 60)
    a, b, c = connect(world, place, ("Ann", "Bo", "Cy"), computers=1)
    c.scene.wire.leave()
    until(lambda: len(a.scene.wire.players) == 3, a, b)
    ann, bo = begin([a, b])
    until(lambda: ann.thrown.keys() == bo.thrown.keys() == {2}, a, b)       # the computer
    for _ in range(10):
        tick(a, b)
    assert ann.off_say() == ("Roll your die", True) and place.room.match.step == 0
    ann.throw_mine()
    ann.throw_mine()
    until(lambda: 0 in ann.thrown and 0 in bo.thrown, a, b)
    assert ann.thrower is None and ann.off_say() == ("Waiting for Bo", False) and bo.thrower == 1
    # Someone who comes back sees what has been thrown so far
    b.hang_up()
    b.go_lobby()
    until(lambda: b.line.on and b.line.rooms, a, b)
    b.line.join(place.room.id)
    until(lambda: isinstance(b.scene, A.Table) and b.scene is not bo, a, b)
    bo = b.scene
    assert bo.thrown == ann.thrown and all(bo.dice[i].shown for i in (0, 2)) and not bo.dice[1].shown
    bo.throw_mine()
    until(lambda: ann.step == bo.step == 1 and ann.mode != "off_roll" and bo.mode != "off_roll", a, b)
    assert ann.off_rolls == bo.off_rolls and ann.contenders == bo.contenders == place.room.match.contenders


def test_the_roll_off_with_older_versions(world, place, monkeypatch):
    """An older game is thrown for, and an older server throws for everyone."""
    b = world()
    monkeypatch.setattr(net, "CAN", [])
    a, = connect(world, place, ("Ann",))
    monkeypatch.setattr(net, "CAN", ["throw"])
    enter(b, place, "Bo")
    until(lambda: b.scene.where == "hall" and b.scene.wire.rooms, a, b)
    b.scene.wire.join(place.room.id)
    until(lambda: len(a.scene.wire.players) == 2, a, b)
    ann, bo = begin([a, b])
    until(lambda: 0 in bo.thrown, a, b)
    assert bo.thrower == 1
    bo.throw_mine()
    until(lambda: bo.step >= 1, a, b)
    a.scene.end_for_all()
    until(lambda: a.scene.where == b.scene.where == "room" if isinstance(a.scene, Lobby) and isinstance(b.scene, Lobby) else False, a, b)
    monkeypatch.setattr(S.Room, "play_on", lambda self, now: self.match.seat is None and self.make("rolloff", []))
    b.line.can = set()
    ann, bo = begin([a, b])
    assert bo.thrower is None and bo.off_say()[0] == "The dice are on their way…" or bo.step
    until(lambda: bo.seat is not None, a, b)
    assert bo.off_rolls.keys() == {0, 1}


def test_shaking_online(world, place):
    a, b = connect(world, place)
    tables = begin([a, b])
    ann = tables[0]
    throw_all([a, b])

    def my_turn():
        act(tables[1])
        return ann.human and ann.mode == "ready"
    until(my_turn, a, b, seconds=20)
    a.ui.held = True
    ann.take_up((400, 300))
    for i in range(8):
        a.ui.click, a.ui.mouse, a.ui.keys = None, (400 + 80 * (i % 2), 300), []
        a.frame(.03)
    step = ann.step
    a.ui.held = False
    a.frame(.03)
    assert ann.hand and ann.hand.thrown and ann.step == step, "kept in the hand until the server answers"
    until(lambda: ann.step == step + 1, a, b)
    assert ann.hand is None and all(d.throw for d in ann.dice)


def test_pictures_for_some(world, place, tmp_path, monkeypatch):
    """Who may wear one, that others see it, and that more people get it without starting anything again."""
    import json as J

    from tests.test_app import picture
    folder = tmp_path / "skins"
    folder.mkdir()
    (folder / "star.png").write_bytes(picture())
    (folder / "wide.png").write_bytes(picture(100, 64))
    (folder / "skins.json").write_text(J.dumps({"star": {"name": "Star", "picture": "star.png", "for": ["ANN"]}}))
    place.server.skins = S.Skins(folder)
    monkeypatch.setattr(A, "settings_path", lambda: tmp_path / "data" / "settings.json")
    a, b = connect(world, place)
    until(lambda: a.settings.skin == "star" and a.ui.skins.get("star") and place.server.find("ann").skin == "star", a, b)
    assert not b.settings.wear and not b.settings.skin
    a.scene.wire.leave()
    until(lambda: a.scene.where == "hall" and place.room.owner is not None, a, b)
    a.scene.wire.join(place.room.id)
    until(lambda: a.scene.where == "room" and len(b.scene.wire.players) == 2, a, b)
    b.ui.skins.pictures.clear()
    begin([b, a])
    me = b.scene.wire.you
    assert b.scene.paints[1 - me][2] == "star" and b.scene.paints[me][2] == ""
    until(lambda: b.ui.skins.get("star"), a, b)
    # Bo asks for it anyway
    b.line.look((1, 2, 3), (4, 5, 6), "star")
    until(lambda: place.server.find("bo").body == (1, 2, 3), a, b)
    assert place.server.find("bo").skin == ""
    # A broken file changes nothing; a good one counts at once
    for text in ("{", '{"star": {"picture": "none.png", "for": "everybody"}}', '{"star": {"picture": "star.png", "for": "Bo"}}',
                 '{"star": {"picture": "wide.png", "for": "everybody"}}'):
        (folder / "skins.json").write_text(text)
        place.server.skins.look()
        assert place.server.skins.allowed("ann") == ["star"] and not place.server.skins.allowed("bo")
    (folder / "skins.json").write_text('{"star": {"picture": "star.png", "for": "everybody"}}')
    until(lambda: b.settings.wear == ["star"] and place.server.find("bo").skin == "star", a, b)
    a.sign_out()
    assert a.settings.skin == "" and not a.settings.wear


def test_avatars(world, place, tmp_path, monkeypatch):
    """Pictures for next to a name: apart from those for dice, put on at once, seen by others, and never on dice."""
    import json as J

    from tests.test_app import picture
    folder = tmp_path / "skins"
    folder.mkdir()
    (folder / "star.png").write_bytes(picture())
    (folder / "card.png").write_bytes(picture(100, 140))
    star = {"name": "Star", "picture": "star.png", "for": ["Ann"]}
    (folder / "skins.json").write_text(J.dumps({"star": star}))
    place.server.skins = skins = S.Skins(folder)
    monkeypatch.setattr(A, "settings_path", lambda: tmp_path / "data" / "settings.json")
    a, b = connect(world, place)
    until(lambda: a.settings.skin == "star" and place.server.find("ann").skin == "star", a, b)
    assert not a.settings.show and not a.scene.can_choose and place.server.find("ann").look[2] == ""
    # A file with something wrong in it changes nothing
    for wrong in ({"star": star}, {"face": {**star, "picture": "card.png"}}, {"face": {**star, "for": "Ann"}}):
        (folder / "avatars.json").write_text(J.dumps(wrong))
        assert not skins.look() and list(skins.all) == ["star"]
        (folder / "avatars.json").unlink()
        skins.look()
    (folder / "avatars.json").write_text(J.dumps({"face": {**star, "name": "Face"}, "moon": {**star, "name": "Moon"}}))
    until(lambda: a.settings.show == ["face", "moon"] and b.line.looks.get("Ann", ("", "", ""))[2] == "face", a, b)
    assert a.settings.face == "face" and a.settings.skin == "star" and a.settings.wear == ["star"]
    assert not b.settings.show and b.settings.face == ""
    until(lambda: a.ui.skins.get("face") and b.ui.skins.get("face"), a, b)
    assert place.server.find("ann").skin == "star"
    a.line.look(*a.settings.me[2:], "face", "", "star")         # each only where it belongs
    until(lambda: place.server.find("ann").skin == "", a, b)
    assert place.server.find("ann").look[2] == ""
    a.settings.next_face()
    assert a.settings.face_name == "Moon"
    a.settings.save()
    again = A.Settings()
    assert (again.show, again.face) == (["face", "moon"], "moon")
    a.settings.next_face()
    assert a.settings.face == "" and a.settings.face_name == "none"
    a.sign_out()
    assert not a.settings.show


def test_through_the_buttons(world, place):
    """Two PCs from the first screen to a game, with clicks and keys only."""
    a, b = world(), world()
    for app, name in ((a, "Ann"), (b, "Bo")):
        app.settings.players[0][0] = name
        tick(app, click=(1070, 650))
        assert app.scene.where == "door" and app.scene.new and app.settings.user == name
        tick(app, click=(300, 400))
        for text in ("secret " + name, CODE.replace("-", " ").upper(), f"127.0.0.1:{place.port}"):
            tick(app, typed=text)
            tick(app, keys=[pygame.K_TAB])
        tick(app, keys=[pygame.K_RETURN])
        until(lambda: app.scene.where == "hall", app)
        assert app.scene.password == ""
    until(lambda: a.scene.others and b.scene.others, a, b)
    tick(a, typed="hello Bo")
    tick(a, keys=[pygame.K_RETURN])
    until(lambda: list(b.scene.wire.hall_chat) == [("Ann", "hello Bo")], a, b)
    tick(a, click=(526, 268))                   # Invite
    tick(a, click=(1100, 746))                  # to 10,000
    until(lambda: b.overlay == "invite" and a.scene.where == "room", a, b)
    assert "Ann invites you" in b.invite_text()[0]
    tick(b, click=(555, 469))
    assert b.overlay == "invite", "not by accident, the moment it appears"
    time.sleep(.65)
    tick(b, click=(555, 469))
    until(lambda: b.scene.where == "room", a, b)
    tick(b, typed="hello all b")
    tick(b, keys=[pygame.K_RETURN])
    until(lambda: a.scene.wire.chat and b.scene.wire.chat, a, b)
    assert list(a.scene.wire.chat) == [("Bo", "hello all b")]
    tick(a, click=(430, 655))
    until(lambda: len(b.scene.wire.players) == 3, a, b)
    tick(a, click=(537, 264 + 58 * 2))
    until(lambda: len(b.scene.wire.players) == 2, a, b)
    tick(a, click=(200, 655))
    assert a.scene.view == "people" and not a.scene.others
    tick(a, click=(200, 655))
    tick(a, click=(1100, 746))
    until(lambda: isinstance(a.scene, A.Table) and isinstance(b.scene, A.Table), a, b)
    tick(a, click=(1070, 740))
    assert a.overlay == "chat"
    tick(a, typed="good luck")
    tick(a, keys=[pygame.K_RETURN])
    until(lambda: b.scene.wire.unread == 1 and b.scene.toast, a, b)
    assert b.scene.toast[0] == "Ann: good luck"
    tick(a, keys=[pygame.K_ESCAPE])
    assert a.overlay is None
    again = A.Settings()
    assert again.server and again.token and again.user in ("Ann", "Bo"), "both keep the same file here"
    assert "secret" not in A.settings_path().read_text("utf-8")


def test_invited_while_playing_alone(world, place):
    """The lobby stays open behind every other screen."""
    a, b = world(), world()
    for app, name in ((a, "Ann"), (b, "Bo")):
        enter(app, place, name)
        until(lambda: app.scene.where == "hall", a, app)
        app.scene.back()
    until(lambda: a.online_label == "Play online (1)", a, b)
    b.go_table()
    alone = b.scene
    a.go_lobby()
    a.scene.wire.invite("Bo", Rules())
    until(lambda: b.overlay == "invite", a, b)
    assert "ends the game" in b.invite_text()[1][-1]
    time.sleep(.65)
    tick(b, keys=[pygame.K_ESCAPE])
    assert b.overlay is None and b.scene is alone
    until(lambda: "Bo cannot play" in a.scene.message, a, b)
    a.scene.wire.leave()                        # the game closes, and with it a new invitation
    until(lambda: not a.scene.wire.leaving, a, b)
    a.scene.wire.say(t="create")
    next(p for p in place.server.people if p.name == "Ann").asked.clear()
    until(lambda: a.scene.where == "room", a, b)
    a.scene.wire.invite("Bo", Rules())
    until(lambda: b.overlay == "invite", a, b)
    a.scene.wire.leave()
    until(lambda: b.overlay is None and b.scene is alone, a, b)


def test_signing_out_and_in(world, place):
    app = world()
    enter(app, place, "Ann")
    until(lambda: app.scene.where == "hall", app)
    scene = app.scene
    scene.view, scene.password, scene.other = "account", "pass of Ann", "quite new"
    tick(app)
    assert scene.where == "account"
    scene.change_password()
    until(lambda: "at least" not in scene.message and scene.where == "hall", app)
    assert "is changed" in scene.message
    app.close()
    app.line = None
    app.go_lobby()                      # as after starting the game again
    until(lambda: app.scene.where == "hall" and app.line.on, app)
    app.scene.sign_out()
    assert app.scene.where == "door" and not app.scene.new and not A.Settings().token
    app.scene.password = "pass of Ann"
    app.scene.sign_in()
    assert "do not go together" in refused(app)
    app.scene.password = "quite new"
    app.scene.sign_in()
    until(lambda: app.scene.where == "hall", app)
    place.server.accounts.reset("Ann")          # whoever runs the server did this
    place.server.accounts.seen = None
    until(lambda: app.scene.where == "door", app)
    assert "sign in again" in app.scene.message


def test_others_see_picks(world, place):
    apps = connect(world, place)
    tables = begin(apps)
    throw_all(apps)
    for _ in range(20):
        me, other = sorted(tables, key=lambda t: not t.human)
        if me.human and not me.asked and me.mode == "ready":
            me.do("roll")
        until(lambda: all(t.mode in ("ready", "choose") and not t.asked and t.step == me.step for t in tables), *apps)
        if me.mode == "choose":
            break
    assert me.human and not other.human
    me.pick_best()
    until(lambda: other.selected == me.selected, *apps)
    step = place.room.match.step
    other.wire.ask(step, "keep", me.selected)       # not their turn
    for _ in range(20):
        tick(*apps)
        time.sleep(.005)
    assert place.room.match.step == step


def test_connection_drops_and_comes_back(world, place, monkeypatch):
    apps = connect(world, place, computers=1)
    begin(apps)
    play(apps, lambda: all(len(p.history) >= 1 for p in apps[1].scene.game.players))
    old = apps[1].scene
    old.wire.out.put(None)              # as if the network went away
    until(lambda: not old.wire.on, *apps)
    assert apps[1].scene is old, "the table stays in view meanwhile"
    until(lambda: old.wire.on and apps[1].scene is not old, *apps)
    a, b = (x.scene for x in apps)
    until(lambda: a.step == b.step and a.idle and b.idle and not a.wire.stream and not b.wire.stream, *apps)
    assert state(a) == state(b) and [p.cpu for p in b.game.players] == [False, False, True]


def test_leaving_and_going_back(world, place):
    apps = connect(world, place, ("Ann", "Bo", "Cy"))
    begin(apps)
    play(apps, lambda: all(p.history for p in apps[0].scene.game.players))
    apps[0].scene.quit_game()           # she runs the room; the next one takes over
    until(lambda: apps[0].scene.where == "hall" and any(r["mine"] for r in apps[0].scene.wire.rooms), *apps)
    [room] = apps[0].scene.wire.rooms
    assert room["mine"] and Lobby.room_lines(room)[2] == "Go back"
    until(lambda: apps[1].scene.game.players[0].cpu and apps[1].scene.wire.runs, *apps)
    before = place.room.match.step
    play(apps[1:], lambda: place.room.match.step > before + 8, 20)
    apps[0].scene.wire.join(room["room"])
    until(lambda: isinstance(apps[0].scene, A.Table), *apps)
    tables = [a.scene for a in apps]
    until(lambda: all(t.idle and not t.wire.stream and t.step == tables[0].step for t in tables), *apps)
    assert state(tables[0]) == state(tables[1]) == state(tables[2])
    assert not any(p.cpu for t in tables for p in t.game.players)


def test_the_end_does_not_wait_for_a_slow_device(world, place):
    a, b = connect(world, place)
    begin([a, b])
    throw_all([a, b])
    until(lambda: all(x.scene.mode in ("ready", "choose") for x in (a, b)), a, b)
    slow = b.scene
    slow.mode, slow.timer, slow.after = "busy", 1000, lambda: None      # still showing something
    b.line.stream.append({"t": "act", "n": 99, "do": "roll", "dice": [], "rolls": [1]})
    a.scene.end_for_all()
    until(lambda: all(isinstance(x.scene, Lobby) and x.scene.where == "room" for x in (a, b)), a, b)
    assert len(b.line.players) == 2 and not b.line.stream


def test_far_behind_skips_ahead(world, place):
    """A phone that slept for a while does not replay everything it missed, move by move."""
    apps = connect(world, place, ("Ann", "Bo", "Cy"))
    begin(apps)
    match = place.room.match
    while True:
        play(apps, lambda: match.seat == 0 and not any(x.scene.wire.stream for x in apps), 20)
        asleep = apps[2].scene
        play(apps[:2], lambda: match.seat == 2 or match.step > asleep.step + 7, 20)
        if match.step > asleep.step + 7:
            break
    until(lambda: apps[2].scene is not asleep, apps[2], seconds=2)
    until(lambda: apps[2].scene.step == place.room.match.step, apps[2], seconds=2)


def test_removed_from_the_room(world, place):
    apps = connect(world, place)
    apps[0].scene.wire.say(t="kick", seat=1)
    until(lambda: apps[1].scene.where == "hall", *apps)
    assert "removed" in apps[1].scene.message
    apps[1].scene.wire.join(apps[1].scene.wire.rooms[0]["room"])
    until(lambda: apps[1].scene.where == "room", *apps)
    begin(apps)
    apps[0].overlay = "chat"
    tick(apps[0], click=(1209, 146))
    assert apps[0].scene.kick == 1
    tick(apps[0], click=(1184, 146))
    until(lambda: isinstance(apps[1].scene, Lobby) and apps[1].scene.where == "hall", *apps)
    until(lambda: apps[0].scene.game.players[1].cpu, *apps)


def test_server_restarts(world, place):
    apps = connect(world, place)
    begin(apps)
    port = place.port
    place.close()
    until(lambda: not any(a.scene.wire.on for a in apps), *apps)
    place.__init__(port, place.accounts)
    until(lambda: all(isinstance(a.scene, Lobby) and a.scene.where == "hall" for a in apps), *apps, seconds=15)
    assert "closed" in apps[0].scene.message


def test_menu_does_not_pause_an_online_game(world, place):
    apps = connect(world, place)
    tables = begin(apps)
    tables[1].throw_mine()
    apps[1].overlay = "menu"
    tables[0].throw_mine()
    until(lambda: tables[1].step >= 1, *apps)


@pytest.mark.parametrize("junk", [dict(t="act", g=1, n=70, do="roll", dice=[], rolls=[1]), dict(t="act"),
                                  dict(t="start", players=[]), dict(t="cpu", seat=9), dict(t="hall", rooms=5), {}])
def test_nonsense_from_the_server(world, place, junk):
    apps = connect(world, place)
    begin(apps)
    apps[1].scene.wire.inbox.put((True, junk))
    until(lambda: isinstance(apps[1].scene, Lobby) and apps[1].scene.where == "off", *apps)
    assert apps[1].scene.message and apps[1].scene.wire is None
    tick(apps[1], click=(200, 427))
    until(lambda: apps[1].scene.where == "hall" and apps[1].scene.wire.rooms, *apps)
    assert apps[1].scene.wire.rooms[0]["mine"]


def refused(app):
    until(lambda: app.scene.wire is None, app, seconds=15)
    return app.scene.message


def test_why_it_does_not_connect(world, place):
    app = world()
    assert enter(app, place, "Ann", code="wrong").where == "door"
    assert "code is not right" in refused(app)
    for status, words in ((404, "no 10,000 server"), (530, "not running")):
        other = HTTPServer(("127.0.0.1", 0), type("H", (BaseHTTPRequestHandler,), {
            "protocol_version": "HTTP/1.1", "log_message": lambda *_: None,
            "do_GET": lambda self, s=status: self.send_error(s, "no")}))
        threading.Thread(target=other.serve_forever, daemon=True).start()
        app.settings.server = f"127.0.0.1:{other.server_port}"
        app.scene.sign_in()
        assert words in refused(app)
        other.shutdown()
        other.server_close()
    app.scene.sign_in()                 # nothing there at all
    assert "Could not reach" in refused(app)
    app.settings.server = "not an address"
    app.scene.sign_in()
    assert "does not look right" in refused(app)


def test_same_player_twice(world, place):
    first, second = world(), world()
    enter(first, place, "Ann")
    until(lambda: first.scene.where == "hall", first)
    enter(second, place, "Ann")
    until(lambda: second.scene.where == "hall" and first.scene.where == "off", first, second)
    assert "another device" in first.scene.message
    for _ in range(30):
        tick(first, second)
        time.sleep(.01)
    assert second.scene.wire.on, "they do not keep pushing each other out"
    first.scene.connect()
    until(lambda: first.scene.where == "hall" and second.scene.where == "off", first, second)


def test_no_connection_when_the_game_starts(world, place):
    """Being signed in, it keeps trying quietly and comes in when it can."""
    app = world()
    enter(app, place, "Ann")
    until(lambda: app.scene.where == "hall", app)
    app.close()
    port = place.port
    place.close()
    app.go_setup()
    app.go_online()
    until(lambda: app.line.trouble, app, seconds=15)
    assert not app.line.ended and app.online_label == "Play online"
    app.go_lobby()
    assert app.scene.where == "hall" and "Trying again" in app.scene.message
    tick(app)
    place.__init__(port, place.accounts)
    until(lambda: app.line.on, app, seconds=15)


def test_addresses_without_encryption():
    assert net.in_the_open("192.168.1.5:47820") and net.in_the_open("http://a.b")
    assert not any(map(net.in_the_open, ("a.b", "localhost:5", "127.0.0.1:5", "", "wss://a.b")))


@pytest.mark.parametrize("typed,url", [
    ("game.example.com", "wss://game.example.com/"), (" HTTPS://Game.Example.com/ ", "wss://game.example.com/"),
    ("wss://a.b", "wss://a.b/"), ("http://a.b:80", "ws://a.b:80/"), ("localhost:47820", "ws://localhost:47820/"),
    ("192.168.1.5:47820", "ws://192.168.1.5:47820/"), ("a.b:99999", None), ("", None), ("a b", None),
    ("a.b/path", None), ("user@a.b", None)])
def test_addresses(typed, url):
    assert net.web_address(typed) == url


@pytest.mark.parametrize("house", [False, True])
def test_coming_in_at_any_moment(world, house):
    """Whatever has happened so far, a table built from the log shows exactly that."""
    app, rules = world(), Rules(house=house)
    seats = [["A", False, *A.seat("")[2:], True], ["B", False, *A.seat("")[2:], True], ["C", True, *A.seat("")[2:], True]]

    class Wire:
        players, you, owner, game_no, log, on, room, unread, ended, watching = seats, 0, 0, 1, [], True, 1, 0, None, False
        owns = runs = staticmethod(lambda *_: True)
        close = staticmethod(lambda: None)
        wearing, thrown, can = ["", "", ""], [], {"throw"}
    wire = Wire()
    wire.rules = rules
    seen = set()
    for seed in range(4):
        match, wire.log = Match("ABC", rules, random.Random(seed)), []
        while not match.over:
            move, dice = ("rolloff", []) if match.seat is None else match.idea()
            n = match.step
            rolls, _ = match.make(move, dice)
            wire.log.append(dict(t="act", g=1, n=n, do=move, dice=dice, rolls=rolls))
            if n % 3 == seed % 3 or n < 4 or match.over:
                table = A.Table(app, wire)
                mine, theirs = table.game, match.game
                assert [(p.total, p.history, p.lost) for p in mine.players] == [
                    (p.total, p.history, p.lost) for p in theirs.players]
                assert (mine.phase, mine.current, mine.values, mine.active, mine.turn_points) == (
                    theirs.phase, theirs.current, theirs.values, theirs.active, theirs.turn_points)
                assert table.step == match.step and table.contenders == match.contenders
                seen.add(table.mode)
                if table.mode == "choose":
                    assert table.kept == 6 - len(mine.active) and all(table.dice[d].shown for d in mine.active)
                    if n % 9 == 0:
                        table.draw()
    assert {"ready", "choose", "over"} <= seen
