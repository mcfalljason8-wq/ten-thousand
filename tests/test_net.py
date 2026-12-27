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


OLD, NEW = "1.0.0", "9.9.9"


@pytest.fixture
def signer(monkeypatch):
    """Signs with a throwaway key that the app is made to trust."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from tools import sign
    key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(update, "PUBLIC_KEY", sign.public(key))
    return lambda version, body=b"MZ" + bytes(range(256)) * 900: sign.sign(body, version, key)


def offered(world, monkeypatch, package):
    """A host with a package, and an older copy that has been offered it."""
    monkeypatch.setattr(update, "FROZEN", True)
    host, app = world(), world()
    host.go_lobby(net.Host([A.seat("Ann")], Rules(), HERE, 0, package=package))
    app.scene.close()
    client = net.Client(f"{HERE}:{host.scene.wire.port}", "Bo", (1, 2, 3), (4, 5, 6))
    monkeypatch.setattr(net, "VERSION", NEW)            # the host's side of the conversation
    client.hello["v"] = OLD
    host.scene.wire.poll()
    app.go_lobby(client)
    monkeypatch.setattr("tenthousand.lobby.VERSION", OLD)
    real = client._offered

    def old_view(msg):
        with monkeypatch.context() as m:
            m.setattr(net, "VERSION", OLD)
            return real(msg)
    client._offered = old_view
    until(lambda: client.offer or client.ended, host, app)
    return host, app, client


def test_update_from_host(world, monkeypatch, signer):
    package, installed = signer(NEW), []
    monkeypatch.setattr(update, "install", lambda data, address: installed.append((data, address)))
    host, app, client = offered(world, monkeypatch, package)
    assert client.offer == (NEW, len(package))
    for _ in range(20):
        tick(host, app, keys=[pygame.K_RETURN, pygame.K_SPACE])
    assert client.got is None and host.scene.wire.updating      # nothing without a click
    app.ui.click = app.ui.mouse = (200, 510)
    app.ui.keys = []
    app.frame(.05)
    until(lambda: not app.running, host, app)
    assert installed == [(package, client.address)]
    assert len(host.scene.wire.players) == 1


@pytest.mark.parametrize("kind", ["unsigned", "tampered", "old", "relabelled"])
def test_bad_updates_are_never_installed(world, monkeypatch, signer, kind):
    good = signer(NEW)
    package = {"unsigned": good[:-96], "old": signer("0.9.0"),
               "tampered": good[:500] + b"!" + good[501:],
               "relabelled": signer("0.9.0")[:-32] + NEW.encode().ljust(16, b"\0") + update.MAGIC}[kind]
    monkeypatch.setattr(update, "install", lambda *a: pytest.fail("installed!"))
    host, app, client = offered(world, monkeypatch, package)
    client.fetch()
    until(lambda: app.scene.wire is None, host, app)
    assert "not genuine" in app.scene.note and app.running


def test_newer_guest_is_told_to_host(world, monkeypatch):
    host, _ = connect(world)
    assert "Host the game yourself" in refused(world, host, v="99.0.0")


def test_signature_check_matches_a_real_library():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from tools import sign
    for i in range(12):
        key = Ed25519PrivateKey.generate()
        text = os.urandom(i * 7)
        good = key.sign(text)
        assert update.signed_by(sign.public(key), text, good)
        assert not update.signed_by(sign.public(key), text + b".", good)
        bad = bytearray(good)
        bad[random.randrange(64)] ^= 1 << random.randrange(8)
        assert not update.signed_by(sign.public(key), text, bytes(bad))
    # RFC 8032, test 1
    assert update.signed_by(
        bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"), b"", bytes.fromhex(
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46b"
            "d25bf5f0595bbe24655141438e7a100b"))


def test_install_swaps_and_rolls_back(tmp_path):
    exe = tmp_path / "Game.exe"
    exe.write_bytes(b"old")
    started = []
    assert update.install(b"new", "1.2.3.4", exe, lambda args, **k: started.append((args, k["env"]))) is None
    assert exe.read_bytes() == b"new" and started[0][0] == [str(exe), "--join", "1.2.3.4"]
    assert started[0][1]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    update.clean_up(exe).join(5)
    assert [p.name for p in tmp_path.iterdir()] == ["Game.exe"]

    def broken(*a, **k):
        raise OSError
    assert "nothing was changed" in update.install(b"newer", "x", exe, broken)
    assert exe.read_bytes() == b"new"
    assert "Could not write" in update.install(b"x", "x", tmp_path / "gone" / "Game.exe")


def test_version_order():
    assert update.newer("1.10.0", "1.9.9") and not update.newer("1.3.0", "1.3.0")
    for junk in (None, 5, "", "1.2", "1.2.3.4", "a.b.c", "1.2.3\n", "٣.1.1"):
        assert not update.newer(junk, "0.0.1") and not update.newer("9.9.9", junk)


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
