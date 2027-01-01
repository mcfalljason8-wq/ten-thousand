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

from tenthousand import accounts as AC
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
    def __init__(self, server, name, can=()):
        self.server, self.name = server, name
        new = {} if name.casefold() in server.accounts.people else {"code": CODE}
        self.person = asyncio.run(server.welcome(
            {"t": "hello", "p": S.PROTOCOL, "user": name, "password": "pass of " + name, "can": list(can), **new}, "ip"))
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


def test_throwing_ones_own_die(place):
    room, (a, b) = full(place, "Ann", "Bo", computers=1)
    a.person.can = {"throw"}                    # b has an older version
    a.say(t="start")
    g, match = room.game_no, room.match
    place.pass_time(10)
    assert match.thrown.keys() == {1, 2} and match.step == 0, "nobody throws for Ann"
    b.say(t="want", g=g, n=0, do="throw", dice=[])
    assert b.last("redo") and match.thrown.keys() == {1, 2}
    a.say(t="want", g=g, n=0, do="throw", dice=[])
    told = [(m["seat"], m["face"]) for m in a.read().got if m["t"] == "off"]
    assert dict(told) == match.thrown and len(told) == 3
    place.pass_time(1)
    act = a.last("act")
    assert act["do"] == "rolloff" and act["rolls"] == [dict(told)[i] for i in range(3)]


def test_the_roll_off_does_not_wait_forever(place):
    room, (a, b) = full(place, "Ann", "Bo")
    a.person.can = b.person.can = {"throw"}
    a.say(t="start")
    place.pass_time(S.THROW - 3)
    assert not room.match.thrown
    place.pass_time(8)
    assert room.match.step == 1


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
    stranger = Guest(place, "Cy")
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
    b = Guest(place, "Bo").say(t="join", room=room.id)
    assert [s.name for s in room.seats] == ["Ann", "Bo"]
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
    assert other.last("chat") is None and other.last("says") is None
    a.say(t="chat", text=" \n ")
    assert len(room.chat) == 1
    assert other.say(t="join", room=room.id).last("chats")["lines"] == [[name, text]]


def test_the_lobby(place):
    """Always open: who is there, what they are doing, and a chat of its own."""
    a, b = Guest(place, "Ann"), Guest(place, "Bo")

    def seen(who):
        return {p[0]: p[1] for p in who.last("hall")["people"]}
    assert seen(a) == seen(b) == {"Ann": "lobby", "Bo": "lobby"} and a.last("hall")["rooms"] == []
    a.say(t="chat", text="anyone for a game?")
    assert b.last("says")["line"] == ["Ann", "anyone for a game?"]
    assert Guest(place, "Cy").last("said")["lines"] == [["Ann", "anyone for a game?"]]
    b.say(t="here", on=False)
    assert seen(a)["Bo"] == "away"
    b.say(t="here", on=True).say(t="create")
    assert seen(a)["Bo"] == "waiting"
    b.say(t="computer").say(t="start")
    assert seen(a)["Bo"] == "playing" and a.last("hall")["rooms"][0]["playing"]
    b.say(t="leave")
    assert b.last("left") and seen(a)["Bo"] == "lobby"
    a.say(t="look", body=[1, 2, 3], pips=[4, 5, 6])
    assert ["Ann", "lobby", [1, 2, 3], [4, 5, 6]] in b.last("hall")["people"]
    place.part(b.person)
    assert "Bo" not in seen(a)
    count = sum(m["t"] == "hall" for m in a.read().got)
    place.pass_time(20)
    assert sum(m["t"] == "hall" for m in a.read().got) == count, "only sent when something changed"


def test_invitations(place):
    a, b, c, d = (Guest(place, n) for n in ("Ann", "Bo", "Cy", "Dee"))
    a.say(t="invite", name="bo", rules={"house": True})
    asked = b.last("invite")
    room = place.rooms[asked["room"]]
    assert asked["by"] == "Ann" and room.owner == 0 and room.rules.house and a.last("lobby")["room"] == room.id
    assert "Bo has been invited" in a.last("note")["why"]
    a.say(t="invite", name="Bo")
    assert "just asked" in a.last("note")["why"] and sum(m["t"] == "invite" for m in b.read().got) == 1
    b.say(t="join", room=room.id)
    assert [s.name for s in room.seats] == ["Ann", "Bo"]
    a.say(t="invite", name="Bo")
    assert "already here" in a.last("note")["why"]
    b.say(t="invite", name="Cy")            # anyone in it may ask
    assert c.last("invite")["names"] == ["Ann", "Bo"]
    c.say(t="decline", room=room.id)
    assert "Cy cannot play" in b.last("note")["why"] and not a.last("note")["why"].startswith("Cy")
    c.say(t="decline", room=room.id).say(t="decline", room=[])
    for name, why in (("Nobody", "not online"), (5, "not online"), ("Ann", None)):
        before = len(a.read().got)
        a.say(t="invite", name=name)
        assert (why in a.last("note")["why"]) if why else len(a.read().got) == before
    # From one game that has not started to another
    d.say(t="create")
    d.say(t="invite", name="Bo")
    b.say(t="join", room=b.last("invite")["room"])
    assert [s.name for s in room.seats] == ["Ann"] and b.last("lobby")["room"] == d.last("lobby")["room"] and b.table["you"] == 1
    d.say(t="start")
    a.say(t="invite", name="Bo")
    assert "in a game" in a.last("note")["why"]
    b.say(t="join", room=room.id)
    assert "Leave the game" in b.last("note")["why"] and b.person.room is not room
    b.say(t="join", room=99)
    assert "closed" in b.last("note")["why"] and b.last("out") is None


# ---- accounts ------------------------------------------------------------------------------------
def admit(accounts, address="ip", **msg):
    """(key, device, token) or the reason why not"""
    try:
        return asyncio.run(accounts.admit(msg, address))
    except AC.Refused as e:
        return e.why


def test_accounts(tmp_path):
    clock, path = Clock(), tmp_path / "accounts.json"
    door = AC.Accounts(CODE, path, clock)
    assert "do not go together" in admit(door, user="Ann", password="long enough")
    assert "family code" in admit(door, user="Ann", password="long enough", code="nope")
    clock.now += 601
    for user, password, why in (("A", "long enough", "2 to 12"), ("x" * 13, "long enough", "2 to 12"), ("<b>", "long enough", "2 to 12"),
                                ("Computer 2", "long enough", "taken"), ("Ann", "short", "at least 8"),
                                ("Annabelle", "annabelle", "not your name"), (None, "long enough", "2 to 12")):
        assert why in admit(door, user=user, password=password, code=CODE), user
        clock.now += 601
    key, device, token = admit(door, user="  Ann\u00e9 B ", password="long enough", code=" Maple otter RIVER 1234 ")
    assert key == "ann\u00e9 b" and door.people[key]["name"] == "Ann\u00e9 B"
    text = path.read_text("utf-8")
    assert token not in text and "long enough" not in text and device in text
    assert admit(door, user="ANNE\u0301 b", password="long enough")[0] == key, "however it is typed"
    assert "do not go together" in admit(door, user="Ann\u00e9 B", password="Long enough")
    assert "taken" in admit(door, user="ann\u00e9 b", password="something else", code=CODE)
    assert admit(door, user="Ann\u00e9 B", password="long enough", code=CODE)[0] == key, "asked twice, on a bad line"
    # Signed in devices need no password, also after a restart
    again = AC.Accounts(CODE, path, clock)
    assert admit(again, user="Ann\u00e9 B", token=token) == (key, device, None)
    for bad in ("x", "", 5, token[:-1], device):
        assert isinstance(admit(again, user="Ann\u00e9 B", token=bad), str)
    for _ in range(AC.DEVICES):
        admit(again, user="Ann\u00e9 B", password="long enough")
    assert "sign in again" in admit(again, user="Ann\u00e9 B", token=token), "the oldest device is out"
    path.write_text('{"people": {"x": {}}}')
    with pytest.raises(KeyError):
        AC.Accounts(CODE, path)


def test_guessing_is_slow():
    clock = Clock()
    door = AC.Accounts(CODE, None, clock)
    token = admit(door, user="Ann", password="long enough", code=CODE)[2]
    for _ in range(AC.PER_PLACE):
        assert "together" in admit(door, "2001:db8:1:2::5", user="Ann", password="wrong one")
    assert "Too many" in admit(door, "2001:db8:1:2:9::9", user="Ann", password="long enough"), "the same house"
    assert "Too many" in admit(door, "2001:db8:1:2::5", user="Bo", password="long enough", code=CODE)
    assert admit(door, "10.0.0.1", user="Ann", password="long enough")[0] == "ann"
    for k in range(AC.PER_NAME):
        last = admit(door, f"10.1.{k}.1", user="Ann", password="wrong one")
    assert "Too many" in last, "nor from everywhere at once"
    assert admit(door, "10.0.0.1", user="Ann", token=token)[0] == "ann", "but Ann plays on"
    clock.now += AC.WINDOW + 1
    assert admit(door, "2001:db8:1:2::5", user="Ann", password="long enough")[0] == "ann"

    async def at_once():
        return await asyncio.gather(*(door.admit({"user": "Ann", "password": "bad guess"}, "9.9.9.9") for _ in range(40)),
                                    return_exceptions=True)
    assert sum("Too many" in e.why for e in asyncio.run(at_once())) == 40 - AC.PER_PLACE


def test_versions():
    server = S.Server(CODE)
    for p, why in ((1, "Please update"), (99, "server needs"), (None, "server needs")):
        with pytest.raises(AC.Refused, match=why):
            asyncio.run(server.welcome({"t": "hello", "p": p, "user": "Ann", "password": "long enough", "code": CODE}, "a"))


def test_changing_and_resetting_a_password(tmp_path, capsys):
    path = tmp_path / "accounts.json"
    place = S.Server(CODE, accounts=path)
    a, b = Guest(place, "Ann"), Guest(place, "Bo")
    other = admit(place.accounts, user="Ann", password="pass of Ann")[2]

    def change(old, new):
        asyncio.run(place.new_password(a.person, {"old": old, "new": new}))
        return a.last("changed")
    assert not change("wrong", "a new password")["ok"]
    assert "at least 8" in change("pass of Ann", "short")["why"]
    assert not change(5, None)["ok"]
    assert change("pass of Ann", "a new password")["ok"]
    assert "again" in admit(place.accounts, user="Ann", token=other)
    assert admit(place.accounts, user="Ann", password="a new password")[0] == "ann"
    place.check_accounts()
    assert a.person in place.people, "this device stays"

    # What whoever runs the server can do, while it runs
    assert S.look_after(["people"], path) == 0 and "Ann " in capsys.readouterr().out
    assert S.look_after(["reset", "ann"], path) == 0
    password = capsys.readouterr().out.split(" is ")[1].split()[0]
    place.check_accounts()
    assert a.person not in place.people and a.person.lost and a.person.bye["again"] and b.person in place.people
    assert "together" in admit(place.accounts, user="Ann", password="a new password")
    assert admit(place.accounts, user="Ann", password=password)[0] == "ann"
    assert S.look_after(["remove", "BO"], path) == 0
    place.check_accounts()
    assert not place.people and "bo" not in place.accounts.people
    assert S.look_after(["reset", "Zed"], path) == 1 and S.look_after(["what"], path) == 2
    path.write_text("{")
    place.check_accounts()
    assert "ann" in place.accounts.people, "a damaged file does not lock everyone out"


def test_signing_out(place):
    a = Guest(place, "Ann")
    token = a.last("welcome")["token"]
    a.say(t="signout")
    assert "sign in again" in admit(place.accounts, user="Ann", token=token)


# ---- over real connections ---------------------------------------------------------------------
async def hello(port, **more):
    ws = await connect(f"ws://127.0.0.1:{port}/", open_timeout=5, close_timeout=1)
    await ws.send(json.dumps({"t": "hello", "p": S.PROTOCOL, "user": "Net", "password": "long enough", "code": CODE, **more}))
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
            a = await hello(port, user="Ann")
            await hear(a, "welcome")
            await a.send(json.dumps({"t": "create"}))
            room = (await hear(a, "lobby"))["room"]
            for junk in ("not json", "[]", "5", '{"t":"create","rules":{"opening_score":"x"}}', "x" * 9000,
                         '{"t":"join","room":[1]}', "[" * 3000):
                bad = await hello(port, user="Junk")
                await hear(bad, "hall")
                await bad.send(junk)
                await bad.close()
            b = await hello(port, user="Bo")
            token = (await hear(b, "welcome"))["token"]
            await b.send(json.dumps({"t": "join", "room": room}))
            await hear(b, "lobby")
            await a.send(json.dumps({"t": "start"}))
            await hear(b, "start")
            assert (await hear(b, "act"))["do"] == "rolloff"
            again = await hello(port, user="Bo", token=token)       # their phone changed networks
            assert "another device" in (await hear(b, "no"))["why"]
            assert (await hear(again, "hall"))["rooms"][0]["mine"]
            await again.send(json.dumps({"t": "join", "room": room}))
            assert (await hear(again, "start"))["log"][0]["do"] == "rolloff"
            await again.send(json.dumps({"t": "password", "old": "long enough", "new": "even longer"}))
            assert (await hear(again, "changed"))["ok"]
            flood = await hello(port, user="Flood")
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


def test_the_level_of_the_computers():
    for sent, level in (({"level": "hard"}, "hard"), ({"level": "easy", "house": True}, "easy"), ({}, "medium"),
                        ({"level": "HARD"}, "medium"), ({"level": ["hard"]}, "medium"), ({"level": True}, "medium")):
        rules = S.read_rules(sent)
        assert rules.level == level and rules.house == sent.get("house", False)
        assert S.asdict(rules)["level"] == level
        assert Match(["Ann", "Computer"], rules).game.rules.level == level
