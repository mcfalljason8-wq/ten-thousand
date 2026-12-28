"""The internet server: rooms and whole games, first without and then over real connections."""
import asyncio
import json
import random
import socket
import subprocess
import sys
import time
import urllib.request

import pytest
from websockets.asyncio.client import connect

from tenthousand import server as S
from tenthousand.match import Match
from tenthousand.rules import Rules

CODE = "maple-otter-river-1234"


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


class Guest:
    """A device that follows the game by itself, as the app does, from what it is sent."""
    def __init__(self, server, name, key=None):
        self.server, self.name = server, name
        self.key = key or f"{name:-<16}"
        self.person, why = server.welcome({"t": "hello", "p": S.PROTOCOL, "code": CODE, "name": name, "key": self.key}, "ip")
        assert why is None, why
        self.game, self.got, self.table = None, [], None

    def say(self, **msg):
        self.server.hear(self.person, json.loads(json.dumps(msg)))
        return self

    def read(self):
        while not self.person.out.empty():
            msg = json.loads(json.dumps(self.person.out.get_nowait()))
            self.got.append(msg)
            if msg["t"] in ("lobby", "start"):
                self.table = msg
            if msg["t"] == "start":
                self.game = Match([p[0] for p in msg["players"]], S.read_rules(msg["rules"]))
                self.cpu = [p[1] for p in msg["players"]]
                for old in msg.get("log", []):
                    self.follow(old)
            else:
                self.follow(msg)
        return self

    def follow(self, msg):
        if msg["t"] == "act":
            assert msg["n"] == self.game.step and self.game.allowed(msg["do"], msg["dice"])
            rolls = iter(msg["rolls"])
            self.game.dice = type("R", (), {"randint": lambda *_: next(rolls)})()
            self.game.make(msg["do"], msg["dice"])
        elif msg["t"] in ("cpu", "back"):
            self.cpu[msg["seat"]] = msg["t"] == "cpu"

    def play(self):
        self.read()
        if self.game and self.game.seat == self.table["you"]:
            move, dice = self.game.idea()
            self.say(t="want", g=self.table["g"], n=self.game.step, do=move, dice=dice)

    def last(self, kind):
        self.read()
        return next((m for m in reversed(self.got) if m["t"] == kind), None)


def state(match):
    return match.step, match.contenders, [(p.total, p.history) for p in match.game.players]


@pytest.fixture
def place():
    clock = Clock()
    server = S.Server(CODE, clock, random.Random(5))

    def run(seconds, *guests):
        for _ in range(int(seconds * 10)):
            clock.now += .1
            for room in list(server.rooms.values()):
                room.tick()
            server.refresh()
            for g in guests:
                g.play()
    server.pass_time = run
    return server


def full(place, *names, rules=None, computers=0):
    guests = [Guest(place, n) for n in names]
    guests[0].say(t="create", rules=rules or {})
    room = next(reversed(place.rooms.values()))
    for g in guests[1:]:
        g.say(t="join", room=room.id)
    for _ in range(computers):
        guests[0].say(t="computer")
    return room, guests


@pytest.mark.parametrize("house,computers", [(False, 0), (True, 2)])
def test_whole_games(place, house, computers):
    room, guests = full(place, "Ann", "Bo", "Cy", rules={"house": house}, computers=computers)
    assert [p[0] for p in guests[2].last("lobby")["players"]] == ["Ann", "Bo", "Cy", "Computer", "Computer 2"][:3 + computers]
    for number in (1, 2):
        guests[0].say(t="start")
        for _ in range(400):
            place.pass_time(20, *guests)
            if room.match.over:
                break
        assert room.match.over and room.game_no == number
        for g in guests:
            assert state(g.read().game) == state(room.match)
    guests[0].say(t="stop")
    assert room.match is None and len(guests[1].last("lobby")["players"]) == 3 + computers


def test_nobody_can_cheat(place):
    room, (a, b) = full(place, "Ann", "Bo")
    b.say(t="start")
    b.say(t="kick", seat=0)
    b.say(t="rules", rules={"house": True})
    assert room.match is None and len(room.seats) == 2 and not room.rules.house, "only the owner runs the room"
    a.say(t="start")
    place.pass_time(12)
    turn, other = (a, b) if room.match.seat == 0 else (b, a)
    step = room.match.step
    g = room.game_no
    for who, msg in ((other, dict(n=step, do="roll", dice=[])), (turn, dict(n=step - 1, do="roll", dice=[])),
                     (turn, dict(n=step, do="bank", dice=[0])), (turn, dict(n=step, do="rolloff", dice=[])),
                     (turn, dict(n=step, do="win", dice=[]))):
        who.say(t="want", g=g, **msg)
        assert room.match.step == step and who.last("redo")
    turn.say(t="want", g=g, n=step, do="roll", dice=[], rolls=[1] * 6)
    assert room.match.step == step + 1
    for bad in ([9], [-1], ["a"], "abc", [0] * 7, [True]):
        with pytest.raises(ValueError):
            turn.say(t="want", g=g, n=step + 1, do="keep", dice=bad)


def test_losing_the_connection_and_coming_back(place):
    room, (a, b) = full(place, "Ann", "Bo", rules={"house": True})
    a.say(t="start")
    place.pass_time(6.5, a, b)
    place.part(b.person)
    assert not room.match.over
    place.pass_time(S.AWAY - 5, a)
    assert not room.seats[1].cpu
    place.pass_time(30, a)
    assert room.seats[1].cpu and a.read().cpu == [False, True]
    before = room.match.step
    place.pass_time(60, a)
    assert room.match.step > before, "the computer plays on"
    stranger = Guest(place, "Bo", key="x" * 20)
    assert not stranger.last("hall")["rooms"][0]["mine"]
    assert "started" in stranger.say(t="join", room=room.id).last("out")["why"]
    again = Guest(place, "Bo")
    assert again.last("hall")["rooms"][0]["mine"]
    again.say(t="join", room=room.id)
    assert state(again.read().game) == state(room.match) and again.cpu == [False, False] and again.table["you"] == 1
    assert a.read().cpu == [False, False]
    place.pass_time(100, a, again)
    assert state(a.read().game) == state(again.read().game) == state(room.match)


def test_a_seat_is_held_before_the_game(place):
    """Switching to another app for a while, say to tell the others, does not cost the room."""
    room, (a,) = full(place, "Ann", rules={"house": True}, computers=1)
    place.part(a.person)
    place.pass_time(S.HOLD - 60)
    assert not room.seats[0].cpu
    again = Guest(place, "Ann")
    assert again.last("hall")["rooms"][0]["mine"]
    table = again.say(t="join", room=room.id).last("lobby")
    assert table["you"] == table["owner"] == 0 and table["players"][0][4] and room.people == [again.person]
    b = Guest(place, "Bo").say(t="join", room=room.id)
    place.part(b.person)
    assert [p[4] for p in again.last("lobby")["players"]] == [True, False, False]
    place.pass_time(S.HOLD + 1)
    assert len(again.last("lobby")["players"]) == 2
    place.part(again.person)
    place.pass_time(S.HOLD + 1)
    assert not place.rooms


def test_owner_leaving_and_empty_rooms(place):
    room, (a, b) = full(place, "Ann", "Bo", computers=1)
    a.say(t="start")
    place.pass_time(10, a, b)
    a.say(t="leave")
    assert room.seats[0].cpu and room.owner == 1 and b.last("owner")["owner"] == 1
    place.part(b.person)
    step = room.match.step
    place.pass_time(S.EMPTY - 100)
    assert room.id in place.rooms and room.match.step == step, "a game with nobody there waits"
    place.pass_time(200)
    assert not place.rooms
    room, (c,) = full(place, "Cy")
    c.say(t="leave")
    assert not place.rooms


def test_kick_full_and_names(place):
    room, (a,) = full(place, "Ann")
    b = Guest(place, "Ann", key="another device, same name").say(t="join", room=room.id)
    assert [s.name for s in room.seats] == ["Ann", "Ann 2"]
    a.say(t="kick", seat=1)
    assert "removed" in b.last("out")["why"] and b.person.room is None and len(room.seats) == 1
    for _ in range(9):
        a.say(t="computer")
    assert len(room.seats) == 6
    assert "full" in b.say(t="join", room=room.id).last("out")["why"]
    a.say(t="kick", seat=3)
    assert len(room.seats) == 5
    a.say(t="kick", seat=0)
    assert room.seats[0].person is a.person


def test_chat(place):
    room, (a, b) = full(place, "Ann", "Bo")
    other = Guest(place, "Cy")
    b.say(t="chat", text="  hi\n\x07 all " + "x" * 500)
    name, text = a.last("chat")["line"]
    assert name == "Bo" and text.startswith("hi all x") and len(text) == 200
    assert other.last("chat") is None
    a.say(t="chat", text=" \n ")
    assert len(room.chat) == 1
    assert other.say(t="join", room=room.id).last("chats")["lines"] == [[name, text]]


def test_the_door():
    clock = Clock()
    door = S.Door(CODE, clock)
    assert door.admit({"code": " Maple otter RIVER 1234 "}, "a") is None
    for bad in ("", None, 5, ["x"], "maple", "é" * 50):
        assert "not right" in door.admit({"code": bad}, "a")
    for _ in range(2):
        door.admit({}, "a")
    assert "Too many" in door.admit({"code": CODE}, "a")
    assert door.admit({"code": CODE}, "b") is None
    clock.now += 601
    assert door.admit({"code": CODE}, "a") is None
    server = S.Server(CODE)
    assert "update" in server.welcome({"t": "hello", "p": 0, "code": CODE}, "a")[1]
    assert "server needs" in server.welcome({"t": "hello", "p": 99, "code": CODE}, "a")[1]


# ---- over real connections ---------------------------------------------------------------------
async def hello(port, **more):
    ws = await connect(f"ws://127.0.0.1:{port}/", open_timeout=5)
    await ws.send(json.dumps({"t": "hello", "p": S.PROTOCOL, "code": CODE, "name": "Net", "key": "k" * 20, **more}))
    return ws


async def hear(ws, kind):
    async with asyncio.timeout(8):
        while True:
            msg = json.loads(await ws.recv())
            if msg["t"] == kind:
                return msg


def test_over_the_wire(monkeypatch):
    monkeypatch.setattr(S, "PACE", dict.fromkeys(S.PACE, .01))

    async def run():
        server = S.Server(CODE)
        async with server.run("127.0.0.1", 0) as port:
            for path in ("", "health", "health/?x=1"):
                page = await asyncio.to_thread(lambda: urllib.request.urlopen(f"http://127.0.0.1:{port}/{path}").read())
                assert b"10,000 server" in page
            wrong = await hello(port, code="nope")
            assert "not right" in (await hear(wrong, "no"))["why"]
            a = await hello(port, name="Ann")
            await hear(a, "welcome")
            await a.send(json.dumps({"t": "create"}))
            room = (await hear(a, "lobby"))["room"]
            for junk in ("not json", "[]", "5", '{"t":"create","rules":{"opening_score":"x"}}', "x" * 9000,
                         '{"t":"join","room":[1]}', "[" * 3000):
                bad = await hello(port, key="j" * 20)
                await hear(bad, "hall")
                await bad.send(junk)
                await bad.close()
            b = await hello(port, name="Bo", key="b" * 20)
            await b.send(json.dumps({"t": "join", "room": room}))
            await hear(b, "lobby")
            await a.send(json.dumps({"t": "start"}))
            await hear(b, "start")
            assert (await hear(b, "act"))["do"] == "rolloff"
            again = await hello(port, name="Bo", key="b" * 20)      # their phone changed networks
            assert (await hear(again, "hall"))["rooms"][0]["mine"]
            await again.send(json.dumps({"t": "join", "room": room}))
            assert (await hear(again, "start"))["log"][0]["do"] == "rolloff"
            flood = await hello(port, key="f" * 20)
            for _ in range(200):
                await flood.send('{"t":"nothing"}')
            await asyncio.wait_for(flood.wait_closed(), 5)
            assert len(server.rooms) == 1 and len(server.people) == 2
            await a.close()
            await again.close()
    asyncio.run(run())


def test_settings_and_starting_it(tmp_path):
    path = tmp_path / "server.json"
    port, listen, code = S.settings(path)
    assert (port, listen) == (47820, "127.0.0.1") and code.count("-") == 3
    assert S.settings(path)[2] == code, "the code stays the same"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    path.write_text(json.dumps({"port": port, "family_code": "our own code"}), "utf-8-sig")     # as Notepad may
    assert S.settings(path) == (port, "127.0.0.1", "our-own-code")
    root = S.Path(S.__file__).parent.parent
    code = "import sys; sys.path.insert(0, sys.argv.pop()); from tenthousand import server; server.main(); "
    run = subprocess.Popen([sys.executable, "-c", code, str(root)], cwd=tmp_path)
    try:
        for _ in range(60):
            time.sleep(.2)
            try:
                page = urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2).read()
                break
            except OSError:
                page = b""
        assert b"10,000 server" in page
        assert subprocess.run([sys.executable, "-c", code, str(root)], cwd=tmp_path, timeout=20).returncode == 1
    finally:
        run.kill()
        run.wait()
    assert "something else using it" in (tmp_path / "server.log").read_text("utf-8")
    for bad in ('{"port": "x", "family_code": "long enough"}', '{"port": 5, "family_code": "short"}', "{"):
        path.write_text(bad)
        with pytest.raises(ValueError):
            S.settings(path)


def test_server_needs_no_screen():
    code = "import sys; sys.modules['pygame'] = None; import tenthousand.server"
    assert subprocess.run([sys.executable, "-c", code], cwd=S.Path(S.__file__).parent.parent).returncode == 0
