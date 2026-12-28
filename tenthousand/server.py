"""The game server: rooms, chat and dice for people playing over the internet.

    python -m tenthousand.server            settings are in server.json beside it

It speaks plain WebSocket on one port of this machine. A Cloudflare tunnel (or any
other proxy) gives it a public name and the encryption. Everything a player sends is
checked here, and all dice are rolled here. No screens are needed to run it.
"""
import asyncio
import contextlib
import hmac
import json
import logging
import logging.handlers
import secrets
import sys
import time
from collections import defaultdict, deque
from dataclasses import asdict
from pathlib import Path

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from . import VERSION
from .match import MOVES, Match
from .net import IVORY, MAX_PLAYERS, PIP, PROTOCOL, read_color, read_dice, read_name, read_rules
from .rules import Rules

MAX_PEOPLE, MAX_ROOMS = 60, 20
MAX_MESSAGE = 4_096
AWAY = 45               # seconds before the computer plays for someone who lost their connection
HOLD = 300              # seconds a lost player keeps their seat before a game starts
EMPTY = 900             # seconds a game without anybody is kept, so that they can come back
CHAT = 50               # lines kept while a room is open; never written down
# Seconds to watch each move before the computer makes the next one.
PACE = {"rolloff": 4.5, "roll": 3.0, "keep": 3.6, "bank": 2.6, "chase": 3.0, "bust": 1.9, "start": 1.5}
WORDS = ("amber apple birch bread brook cedar cherry cloud clover coral daisy ember fable fern flint "
         "forest garden ginger harbor hazel honey island ivory jasper kettle lantern lemon lily maple "
         "marble meadow mellow mint moss nutmeg ocean olive orchard otter paper pebble pepper pine "
         "plum poppy quartz quilt rabbit raven river robin rocket saddle silver sparrow summer tiger "
         "timber tulip velvet walnut willow winter").split()
log = logging.getLogger("tenthousand")


def clean(text, limit):
    return "".join(c for c in str(text) if c.isprintable()).strip()[:limit]


# ---- people ----------------------------------------------------------------------------
class Door:
    """Decides who may come in. For now everyone shares one code; accounts with a
    password would replace admit() and leave the rest of the server as it is."""
    TRIES, WINDOW = 8, 600

    def __init__(self, code, clock=time.monotonic):
        self.code, self.clock = code, clock
        self.wrong = defaultdict(deque)         # address -> times of wrong codes

    def admit(self, msg, address):
        """Why this person may not come in, or None."""
        now, wrong = self.clock(), self.wrong[address]
        while wrong and now - wrong[0] > self.WINDOW:
            wrong.popleft()
        if len(wrong) >= self.TRIES:
            return "Too many wrong codes. Try again in ten minutes."
        given = clean(msg.get("code", ""), 100).lower().replace(" ", "-").encode()
        if hmac.compare_digest(given, self.code.lower().encode()):
            self.wrong.pop(address, None)
            return None
        wrong.append(now)
        if len(self.wrong) > 10_000:
            self.wrong.clear()
        return "That family code is not right."


class Person:
    """Someone connected."""
    def __init__(self, name, body, pips, key):
        self.name, self.body, self.pips = name, body, pips
        self.key = key                          # known only to their device; gets their seat back
        self.room = None
        self.out = asyncio.Queue(maxsize=400)
        self.lost = False
        self.bye = None                         # a last word before hanging up

    def send(self, **msg):
        try:
            self.out.put_nowait(msg)
        except asyncio.QueueFull:               # not reading; hang up
            self.lost = True


class Seat:
    def __init__(self, name, body, pips, person=None):
        self.name, self.body, self.pips = name, body, pips
        self.person = person
        self.key = person.key if person else None       # None: a computer player
        self.cpu = person is None                       # who is playing it right now
        self.left = None                                # when their connection was lost

    def line(self):
        return [self.name, self.cpu, self.body, self.pips, self.person is not None]


# ---- a room ------------------------------------------------------------------------------
class Room:
    def __init__(self, number, rules, clock=time.monotonic, rng=None):
        self.id, self.rules, self.clock, self.rng = number, rules, clock, rng
        self.seats, self.chat = [], deque(maxlen=CHAT)
        self.match, self.game_no = None, 0
        self.log = []                           # what happened in this game, for people coming back
        self.ready = self.quiet = 0.0           # when the last move has been watched; nobody here since

    @property
    def people(self):
        return [s.person for s in self.seats if s.person]

    @property
    def owner(self):
        """The person who has been here longest runs the room."""
        return next((i for i, s in enumerate(self.seats) if s.person), None)

    def tell(self, skip=None, **msg):
        for person in self.people:
            if person is not skip:
                person.send(**msg)

    def table(self, kind, seat, **more):
        self.seats[seat].person.send(
            t=kind, g=self.game_no, room=self.id, owner=self.owner, you=seat,
            players=[s.line() for s in self.seats], rules=asdict(self.rules), **more)

    def show(self):
        for i, s in enumerate(self.seats):
            if s.person:
                self.table("lobby", i)

    def add(self, name, body, pips, person=None):
        taken, base, k = {s.name for s in self.seats}, name, 2
        while name in taken:
            name, k = f"{base[:10]} {k}", k + 1
        self.seats.append(Seat(name, body, pips, person))

    # -- coming and going --
    def enter(self, person):
        """Why not, or None."""
        for i, s in enumerate(self.seats):
            if s.key == person.key and s.person is None:        # back in their own seat
                if s.cpu:
                    s.cpu = False
                    self.note(t="back", seat=i)     # before they are here: they get it with the rest
                s.person, s.left, person.room = person, None, self
                if self.match:
                    self.table("start", i, log=self.log)
                    self.tell(skip=person, t="away", seat=i, away=False)
                    self.tell(skip=person, t="owner", owner=self.owner)
                else:
                    self.show()
                self.greet(person)
                return None
        if any(s.key == person.key for s in self.seats):
            return "You are already in that room."
        if self.match:
            return "That game has already started."
        if len(self.seats) >= MAX_PLAYERS:
            return "That room is full."
        self.add(person.name, person.body, person.pips, person)
        person.room = self
        self.show()
        self.greet(person)
        return None

    def greet(self, person):
        person.send(t="chats", lines=list(self.chat))

    def leave(self, person, lost=False):
        i = next(i for i, s in enumerate(self.seats) if s.person is person)
        seat, person.room = self.seats[i], None
        seat.person = None
        if not self.people:
            self.quiet = self.clock()
        seat.left = self.clock() if lost else float("-inf")     # on purpose: no need to wait
        if not self.match:
            if not lost:
                self.seats.pop(i)
            self.show()
            return
        self.tell(t="away", seat=i, away=True)
        self.tell(t="owner", owner=self.owner)
        self.tick()

    def note(self, **msg):
        """Tell everyone something that belongs to the game, and remember it."""
        self.tell(**msg)
        self.log.append(msg)

    # -- what people ask for --
    def hear(self, person, msg):
        kind = msg.get("t")
        seat = next(i for i, s in enumerate(self.seats) if s.person is person)
        if kind == "chat":
            text = clean(msg.get("text", ""), 200)
            if text:
                line = [self.seats[seat].name, text]
                self.chat.append(line)
                self.tell(t="chat", line=line)
        elif kind == "want":
            self.want(person, seat, msg)
        elif kind == "sel":
            if self.match and self.match.seat == seat and msg.get("g") == self.game_no and type(msg.get("n")) is int:
                self.tell(skip=person, t="sel", g=self.game_no, n=msg["n"], dice=read_dice(msg.get("dice")))
        elif kind == "again":                   # they fell behind, say with the phone in a pocket
            if self.match:
                self.table("start", seat, log=self.log)
        elif seat == self.owner:
            self.manage(kind, msg)

    def manage(self, kind, msg):
        """Things only the room's owner may do."""
        idle = self.match is None or self.match.over
        if kind == "start" and idle and len(self.seats) > 1:
            self.start()
        elif kind == "stop" and self.match:
            self.match = None
            self.seats = [s for s in self.seats if s.person or s.key is None]
            self.show()
        elif kind == "kick" and type(msg.get("seat")) is int and 0 <= msg["seat"] < len(self.seats):
            i = msg["seat"]
            s = self.seats[i]
            if s.person and i != self.owner:
                gone = s.person
                self.leave(gone)
                s.key = secrets.token_hex(8)                    # and they cannot take the seat back
                gone.send(t="out", why="You were removed from that room.")
            elif not s.person and not self.match:
                self.seats.pop(i)
                self.show()
        elif self.match is None and kind == "rules":
            self.rules = read_rules(msg["rules"])
            self.show()
        elif self.match is None and kind == "computer" and len(self.seats) < MAX_PLAYERS:
            self.add("Computer", read_color(msg.get("body"), IVORY), read_color(msg.get("pips"), PIP))
            self.show()

    # -- playing --
    def start(self):
        # Whoever left the last game does not play in the next one.
        self.seats = [s for s in self.seats if s.person or s.key is None]
        if len(self.seats) < 2:
            self.match = None
            self.show()
            return
        self.match = Match([s.name for s in self.seats], self.rules, self.rng)
        self.game_no += 1
        self.log = []
        for i, s in enumerate(self.seats):
            if s.person:
                self.table("start", i)
        self.ready = self.clock() + PACE["start"]

    def want(self, person, seat, msg):
        match = self.match
        if not match or msg.get("g") != self.game_no:
            return
        dice, move = read_dice(msg.get("dice")), msg.get("do")
        if (msg.get("n") == match.step and match.seat == seat and not self.seats[seat].cpu
                and move in MOVES and move != "rolloff" and match.allowed(move, dice)):
            self.make(move, dice)
        else:
            person.send(t="redo", n=match.step)

    def make(self, move, dice):
        step = self.match.step
        rolls, bust = self.match.make(move, dice)
        self.note(t="act", g=self.game_no, n=step, do=move, dice=list(dice), rolls=rolls)
        now = self.clock()              # quick moves add up, but nobody waits longer than this
        self.ready = min(now + 10, max(self.ready, now) + PACE[move] + PACE["bust"] * bust)

    def tick(self):
        """Several times a second: the roll-off, computer players and people who are away."""
        match, now = self.match, self.clock()
        if not match:
            here = [s for s in self.seats if s.left is None or now - s.left < HOLD]
            if len(here) < len(self.seats):
                self.seats = here
                self.show()
        if not match or match.over:
            return
        for i, s in enumerate(self.seats):
            if s.left is not None and not s.cpu and now - s.left >= AWAY:
                s.cpu = True
                self.note(t="cpu", seat=i)
        if now < self.ready or not self.people:         # nobody watching: wait for them
            return
        if match.seat is None:
            self.make("rolloff", [])
        elif self.seats[match.seat].cpu:
            self.make(*match.idea())

    @property
    def finished(self):
        if self.people:
            return False
        if self.match and not self.match.over:
            return self.clock() - self.quiet > EMPTY
        return not any(s.key and self.clock() - s.left < HOLD for s in self.seats)


# ---- the whole place -------------------------------------------------------------------------
class Server:
    def __init__(self, code, clock=time.monotonic, rng=None):
        self.door, self.clock, self.rng = Door(code, clock), clock, rng
        self.people, self.rooms = set(), {}
        self.next_room = 1
        self.shown = None

    # -- the hall: everyone who is not in a room sees the list of rooms --
    def hall(self, person=None):
        for p in [person] if person else [p for p in self.people if p.room is None]:
            p.send(t="hall", rooms=[{
                "room": r.id, "names": [s.name for s in r.seats],
                "playing": r.match is not None,
                "open": r.match is None and len(r.seats) < MAX_PLAYERS,
                "mine": any(s.key == p.key and s.person is None for s in r.seats)} for r in self.rooms.values()])

    def refresh(self):
        """Drop finished rooms, and send the list out again if it changed."""
        for number in [n for n, r in self.rooms.items() if r.finished]:
            del self.rooms[number]
            log.info("room %s closed", number)
        state = [(r.id, [(s.name, s.person is None) for s in r.seats], r.match is None) for r in self.rooms.values()]
        if state != self.shown:
            self.shown = state
            self.hall()

    def hear(self, person, msg):
        if person.room:
            if msg.get("t") == "leave":
                person.room.leave(person)
                self.hall(person)
            else:
                room = person.room
                before = room.people
                room.hear(person, msg)
                for gone in before:
                    if gone.room is None:
                        self.hall(gone)
        elif msg.get("t") == "create":
            if len(self.rooms) >= MAX_ROOMS:
                person.send(t="out", why="There are too many rooms already.")
                return
            rules = read_rules(msg["rules"]) if isinstance(msg.get("rules"), dict) else Rules()
            room = self.rooms[self.next_room] = Room(self.next_room, rules, self.clock, self.rng)
            self.next_room += 1
            room.enter(person)
            log.info("room %s opened by %s", room.id, person.name)
        elif msg.get("t") == "join":
            room = self.rooms.get(msg.get("room")) if type(msg.get("room")) is int else None
            why = room.enter(person) if room else "That room has closed."
            if why:
                person.send(t="out", why=why)
        self.refresh()

    def part(self, person):
        self.people.discard(person)
        if person.room:
            person.room.leave(person, lost=True)
        self.refresh()

    # -- connections --
    def welcome(self, msg, address):
        """(person, None) or (None, why not)"""
        if not isinstance(msg, dict) or msg.get("t") != "hello":
            return None, "That was not a 10,000 game."
        if msg.get("p") != PROTOCOL:
            old = type(msg.get("p")) is int and msg["p"] < PROTOCOL
            return None, ("Your game is too old for this server. Please update it." if old
                          else "This server needs to be updated first.")
        why = self.door.admit(msg, address)
        if why:
            log.warning("turned away %s: %s", address, why)
            return None, why
        if len(self.people) >= MAX_PEOPLE:
            return None, "The server is full."
        key = msg.get("key")
        if not isinstance(key, str) or not 16 <= len(key) <= 64:
            return None, "That was not a 10,000 game."
        for old in [p for p in self.people if p.key == key]:    # the same device again: the old line is dead
            old.lost, old.bye = True, "You are playing from another window or device now."
            old.send()                                          # wakes write()
            self.part(old)
        person = Person(read_name(msg.get("name")), read_color(msg.get("body"), IVORY),
                        read_color(msg.get("pips"), PIP), key)
        self.people.add(person)
        person.send(t="welcome", v=VERSION)
        self.hall(person)
        return person, None

    async def talk(self, ws):
        address = ws.request.headers.get("CF-Connecting-IP") or str((ws.remote_address or ["?"])[0])
        person = writer = None
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
            person, why = self.welcome(msg, address)
            if why:
                await asyncio.sleep(1)                          # makes guessing codes slow
                await ws.send(json.dumps({"t": "no", "why": why}))
                return
            log.info("%s connected", person.name)
            writer = asyncio.create_task(self.write(ws, person))
            allowance, last = 60.0, self.clock()
            async for text in ws:
                now = self.clock()
                allowance, last = min(60, allowance + (now - last) * 15) - 1, now
                if allowance < 0 or person.lost:
                    break
                msg = json.loads(text)
                if not isinstance(msg, dict):
                    break
                self.hear(person, msg)
        except (ConnectionClosed, TimeoutError):
            pass
        except (ValueError, KeyError, TypeError, IndexError, OverflowError, AttributeError, RecursionError):
            log.warning("nonsense from %s", address)
        finally:
            if person:
                if person in self.people:
                    self.part(person)
                log.info("%s disconnected", person.name)
            if writer:
                writer.cancel()

    async def write(self, ws, person):
        with contextlib.suppress(ConnectionClosed):
            while not person.lost:
                try:
                    msg = await asyncio.wait_for(person.out.get(), 5)
                except TimeoutError:
                    continue
                if not person.lost:
                    await ws.send(json.dumps(msg, separators=(",", ":")))
            if person.bye:
                await ws.send(json.dumps({"t": "no", "why": person.bye}))
        await ws.close()

    async def clock_work(self):
        while True:
            await asyncio.sleep(.1)
            for room in list(self.rooms.values()):
                try:
                    room.tick()
                except Exception:               # one broken room must not stop the others
                    log.exception("room %s", room.id)
                    self.rooms.pop(room.id, None)
                    for person in room.people:
                        person.room = None
                        person.send(t="out", why="Something went wrong in that room, so it was closed.")
                        self.hall(person)
            self.refresh()

    @contextlib.asynccontextmanager
    async def run(self, listen, port):
        def page(connection, request):
            if "websocket" not in request.headers.get("Upgrade", "").lower():       # a browser, not the game
                return connection.respond(200, f"10,000 server {VERSION}\n")

        work = asyncio.create_task(self.clock_work())
        try:
            async with serve(self.talk, listen, port, max_size=MAX_MESSAGE, max_queue=32, process_request=page,
                             ping_interval=20, ping_timeout=25, close_timeout=2) as server:
                yield server.sockets[0].getsockname()[1]
        finally:
            work.cancel()


# ---- starting it --------------------------------------------------------------------------------
def settings(path):
    """Read server.json, writing one with a new code the first time."""
    if not path.exists():
        code = "-".join([*(secrets.choice(WORDS) for _ in range(3)), str(1000 + secrets.randbelow(9000))])
        path.write_text(json.dumps({"port": 47820, "listen": "127.0.0.1", "family_code": code}, indent=2) + "\n", "utf-8")
    data = json.loads(path.read_text("utf-8-sig"))
    port, listen, code = data["port"], data.get("listen", "127.0.0.1"), str(data["family_code"]).strip()
    if type(port) is not int or not 0 < port < 65536:
        raise ValueError("port must be a number from 1 to 65535")
    if len(code) < 8:
        raise ValueError("family_code must have at least 8 characters")
    return port, listen, code.replace(" ", "-")


async def forever(port, listen, code):
    async with Server(code).run(listen, port):
        log.info("10,000 server %s is listening on %s port %s", VERSION, listen, port)
        await asyncio.Event().wait()


def main():
    home = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()
    handlers = [logging.handlers.RotatingFileHandler(home / "server.log", maxBytes=500_000, backupCount=2, encoding="utf-8")]
    if sys.stderr:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers, format="%(asctime)s  %(message)s")
    logging.getLogger("websockets").setLevel(logging.CRITICAL)      # scanners make it chatty
    try:
        port, listen, code = settings(home / "server.json")
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.error("server.json is not usable: %s", e)
        sys.exit(1)
    if sys.stdout:
        print(f"Family code: {code}")
    try:
        asyncio.run(forever(port, listen, code))
    except OSError as e:
        log.error("Could not listen on port %s. Is something else using it? (%s)", port, e)
        sys.exit(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
