"""Several copies of the real app playing each other over real sockets on this PC."""
import json
import os
import random
import socket
import time

os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
import pygame
import pytest

from tenthousand import app as A
from tenthousand import net, update
from tenthousand.lobby import Lobby
from tenthousand.rules import Rules

HERE = "127.0.0.1"


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Makes apps; draws no dice so that whole games run quickly."""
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
        a.scene.close()


def tick(*apps, dt=.05, keys=()):
    for a in apps:
        a.ui.click, a.ui.mouse, a.ui.keys, a.ui.typed = None, (-1, -1), list(keys), ""
        a.frame(dt)


def until(check, *apps, seconds=8):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "timed out: " + "; ".join(
            f"{type(s).__name__} step={getattr(s, 'step', '')} mode={getattr(s, 'mode', '')} "
            f"seat={getattr(s, 'seat', '')} note={getattr(s, 'note', '')}" for s in (a.scene for a in apps))
        tick(*apps)
        time.sleep(.001)


def connect(world, names=("Bo",), rules=Rules(), host_players=None):
    host = world()
    wire = net.Host(host_players or [A.seat("Ann")], rules, HERE, 0)
    host.go_lobby(wire)
    guests = []
    for name in names:
        g = world()
        g.scene.close()
        client = net.Client(f"{HERE}:{wire.port}", name, (10, 20, 200), (255, 255, 255))
        g.go_lobby(client)
        guests.append(g)
        until(lambda: client.players, host, *guests)
    until(lambda: all(len(g.scene.wire.players) == len(wire.players) for g in guests), host, *guests)
    return host, guests


def begin(host, guests):
    host.scene.wire.start()
    host.go_table(host.scene.wire)
    until(lambda: all(isinstance(g.scene, A.Table) for g in guests), host, *guests)
    return [a.scene for a in (host, *guests)]


def act(table):
    """Play a sensible move for whoever sits at this PC."""
    if table.asked:
        return
    if table.mode == "off_wait" and table.leads:
        table.do("rolloff")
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


def state(table):
    g = table.game
    return [(p.name, p.total, p.history) for p in g.players], g.final_by


def test_lobby_and_whole_games(world, monkeypatch):
    random.seed(3)
    monkeypatch.setattr(A.Table, "draw", lambda self: None)     # drawn games are tested elsewhere
    host, guests = connect(world, ("Bo", "Ann"), Rules(house=True, opening_score=600),
                           [A.seat("Ann"), A.seat("Robo", True)])
    bo = guests[0].scene.wire
    assert [p[0] for p in bo.players] == ["Ann", "Robo", "Bo", "Ann 2"]     # no two alike
    assert bo.players[2] == ["Bo", False, (10, 20, 200), (255, 255, 255)]
    assert bo.rules.opening_score == 600 and bo.you == 2
    apps = [host, *guests]
    tables = begin(host, guests)
    for again in range(2):
        def done():
            for t in tables:
                act(t)
            return all(t.mode == "over" for t in tables)
        until(done, *apps, seconds=50)
        assert state(tables[0]) == state(tables[1]) == state(tables[2])
        assert tables[0].game.leader_total >= 10_000
        if not again:
            tick(host, keys=[pygame.K_RETURN])          # play again takes everyone along
            until(lambda: all(a.scene not in tables for a in apps), *apps)
            tables = [a.scene for a in apps]
    tables[0].quit_game()
    until(lambda: all(isinstance(a.scene, Lobby) for a in apps), *apps)
    assert guests[0].scene.wire.players


def to_turn_of(seat, tables, apps):
    """Roll off, then play until it is this seat's turn to roll."""
    def there():
        if all(t.seat == seat and t.mode == "ready" for t in tables):
            return True
        for t in tables:
            if t.seat != seat or t.mode != "ready":
                act(t)
    until(there, *apps, seconds=20)


def test_others_see_picks_and_cannot_move_for_you(world):
    host, guests = connect(world)
    tables = h, b = begin(host, guests)
    to_turn_of(1, tables, (host, *guests))
    before = h.step
    guests[0].scene.wire.link.send(t="want", g=1, n=before, do="bank", dice=[])     # nothing to bank
    guests[0].scene.wire.link.send(t="want", g=1, n=before, do="roll", dice=[], rolls=[1] * 6)
    until(lambda: h.step > before and h.idle and b.step == h.step and b.idle, host, *guests)
    if h.mode == "choose":
        assert not h.human and b.human
        b.pick_best()
        until(lambda: h.selected == b.selected, host, *guests)
        step = h.step
        b.wire.link.send(t="want", g=1, n=step, do="keep", dice=[0, 0])
        b.wire.link.send(t="want", g=1, n=step, do="keep", dice="junk")
        b.wire.link.send(t="want", g=1, n=step, do="bank", dice=[9])
        for _ in range(20):
            tick(host, *guests)
            time.sleep(.005)
        assert h.step == step
    to_turn_of(0, tables, (host, *guests))
    step = h.step
    b.wire.link.send(t="want", g=1, n=step, do="roll", dice=[])      # not Bo's turn
    for _ in range(20):
        tick(host, *guests)
        time.sleep(.005)
    assert h.step == step and h.mode == "ready"


def test_computer_takes_over_when_someone_leaves(world):
    host, guests = connect(world, ("Bo", "Cy"))
    tables = begin(host, guests)
    to_turn_of(1, tables, (host, *guests))
    guests[0].leave_network("")
    rest = [tables[0], tables[2]]
    until(lambda: all(t.game.players[1].cpu for t in rest), host, guests[1])
    until(lambda: all(t.game.players[1].history for t in rest) and (act(rest[0]), act(rest[1])), host, guests[1])
    assert [p.cpu for p in rest[0].game.players] == [False, True, False]
    before = len(rest[0].game.players[1].history)
    until(lambda: (act(rest[0]), act(rest[1])) and len(rest[1].game.players[1].history) > before,
          host, guests[1], seconds=20)


def test_guest_is_told_when_the_host_goes(world):
    host, guests = connect(world)
    begin(host, guests)
    host.scene.close()
    until(lambda: isinstance(guests[0].scene, Lobby), guests[0])
    assert "host" in guests[0].scene.note


def test_menu_does_not_pause_a_network_game(world):
    host, guests = connect(world)
    h, b = begin(host, guests)
    guests[0].overlay = "menu"
    h.do("rolloff")
    until(lambda: b.step == 1, host, *guests)


def test_out_of_step_guest_stops_cleanly(world):
    host, guests = connect(world)
    begin(host, guests)
    host.scene.wire.tell(t="act", n=7, do="roll", dice=[], rolls=[1])
    until(lambda: isinstance(guests[0].scene, Lobby), guests[0])
    assert "step" in guests[0].scene.note


def refused(world, host, **changes):
    client = net.Client(f"{HERE}:{host.scene.wire.port}", "Zed", (1, 2, 3), (4, 5, 6))
    client.hello.update(changes)
    until(lambda: client.poll() or client.ended, host)
    return client.ended


def test_other_versions_are_told_what_to_do(world):
    host, _ = connect(world)
    why = refused(world, host, v="1.4.0")
    assert update.PAGE in why and len(why) < 120        # old copies cut it off there
    assert "host needs to update" in refused(world, host, v="99.0.0")


def test_refusals(world, monkeypatch):
    host, guests = connect(world)
    assert "version" in refused(world, host, v="0.1")
    host.scene.wire.remove(1)
    until(lambda: guests[0].scene.wire is None, host, *guests)
    assert "removed" in guests[0].scene.note
    host.scene.wire.players += [A.seat(f"P{i}") for i in range(5)]
    host.scene.wire.links += [None] * 5
    assert "full" in refused(world, host)
    host.scene.wire.start()
    assert "started" in refused(world, host)


@pytest.mark.parametrize("junk", [b"GET / HTTP/1.1\r\n\r\n", b"[1,2]\n", b"\xff\x00\n", b"[" * 5000 + b"\n",
                                  b"x" * 200_000, b'{"t":"want"}\n',
                                  json.dumps({"t": "hello", "v": net.VERSION, "name": {"a": 1}, "body": "red",
                                              "pips": [1e999, 0, 0]}).encode() + b"\n"])
def test_junk_does_not_hurt_the_host(world, junk):
    host, guests = connect(world)
    with socket.create_connection((HERE, host.scene.wire.port)) as s:
        try:
            s.sendall(junk)
        except OSError:
            pass
        for _ in range(30):
            tick(host, *guests)
            time.sleep(.005)
    until(lambda: len(host.scene.wire.players) == 2, host, *guests)
    begin(host, guests)


def test_finding_games():
    host = net.Host([A.seat("Ann")], Rules(), HERE, 0)
    finder = net.Finder([HERE], host.find_port)
    end = time.monotonic() + 5
    while not finder.games() and time.monotonic() < end:
        time.sleep(.02)
    [game] = finder.games()
    assert game["address"] == f"{HERE}:{host.port}" and game["name"] == "Ann" and game["open"] and game["same"]
    finder.close()
    host.close()


def test_bad_addresses():
    for address in ("", ":5", "pc:abc", "pc:99999"):
        assert net.Client(address, "A", (0, 0, 0), (1, 1, 1)).ended
