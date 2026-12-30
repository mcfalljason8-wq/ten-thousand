"""The game server: the lobby, games, chat and dice for people playing over the internet.

    python -m tenthousand.server                    settings are in server.json beside it
    python -m tenthousand.server people             who has an account
    python -m tenthousand.server reset "Name"       a new password for someone who forgot theirs
    python -m tenthousand.server remove "Name"      take an account away

It speaks plain WebSocket on one port of this machine. A Cloudflare tunnel (or any
other proxy) gives it a public name and the encryption. Everything a player sends is
checked here, and all dice are rolled here. No screens are needed to run it.
"""
import asyncio
import base64
import contextlib
import itertools
import json
import logging
import logging.handlers
import secrets
import sys
import time
from collections import deque
from dataclasses import asdict
from pathlib import Path

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from . import VERSION
from .accounts import Accounts, Refused, key_of, read_user
from .match import MOVES, Match
from .net import IVORY, MAX_PLAYERS, PIP, PROTOCOL, picture_for, read_color, read_dice, read_large, read_picture, read_rules, read_skin, show_time
from .rummy_match import RummyMatch
from .rummy_match import read_rules as read_rummy

MAX_PEOPLE, MAX_ROOMS = 60, 20
MAX_MESSAGE = 4_096
AWAY = 45               # seconds before the computer plays for someone who lost their connection
HOLD = 300              # seconds a lost player keeps their seat before a game starts
EMPTY = 900             # seconds a game without anybody is kept, so that they can come back
CHAT = 50               # lines kept in the lobby and in each room; never written down
ASK_AGAIN = 10          # seconds before the same person can be invited again
TALK = 60, 15           # messages someone may send at once, and every second after that
# Seconds to watch each move before the computer makes the next one.
PACE = {"rolloff": 4.5, "roll": 3.0, "keep": 3.6, "bank": 2.6, "chase": 3.0, "bust": 1.9, "start": 1.5, "throw": .6, "show": 1.0}
THROW = 40              # seconds before the die of someone who does not throw it in the roll-off is thrown
WORDS = ("amber apple birch bread brook cedar cherry cloud clover coral daisy ember fable fern flint "
         "forest garden ginger harbor hazel honey island ivory jasper kettle lantern lemon lily maple "
         "marble meadow mellow mint moss nutmeg ocean olive orchard otter paper pebble pepper pine "
         "plum poppy quartz quilt rabbit raven river robin rocket saddle silver sparrow summer tiger "
         "timber tulip velvet walnut willow winter").split()
log = logging.getLogger("tenthousand")


def clean(text, limit):
    return "".join(c for c in str(text) if c.isprintable()).strip()[:limit]


# ---- pictures on the dice -----------------------------------------------------------------
class Skins:
    """What is in the folder "skins" beside the server. skins.json there says who may use what:
    {"star": {"name": "Star", "picture": "star.png", "for": ["Ann", "Bob"]}}, or "for": "everybody".
    A square picture is for dice, one shaped like a card is for the back of cards. With "large": "star-large.webp"
    there is also a large one, for when the players are introduced and for the podium."""
    def __init__(self, folder=None):
        self.path = folder and folder / "skins.json"
        self.all, self.seen = {}, None          # skin -> (name, digest, PNG, what for, accounts or None for everybody)
        self.large = {}                         # skin -> (digest, picture)
        self.look()

    def look(self):
        """Read it again if it changed. True if it did."""
        try:
            stamp = self.path and self.path.stat().st_mtime_ns
        except OSError:
            stamp = None
        if stamp == self.seen:
            return False
        self.seen, found, large = stamp, {}, {}
        try:
            for skin, about in json.loads(self.path.read_text("utf-8-sig")).items() if stamp else ():
                data = (self.path.parent / about["picture"]).read_bytes()
                digest, who = read_picture(data), about["for"]
                if read_skin(skin) != skin or not digest or who != "everybody" and not isinstance(who, list):
                    raise ValueError(f"{skin!r} needs a PNG 32 to 512 pixels wide, square or shaped like a card, and a list of names")
                found[skin] = (str(about.get("name", skin))[:20], digest, data, picture_for(data),
                               None if who == "everybody" else {key_of(str(name)) for name in who})
                if "large" in about:
                    data = (self.path.parent / about["large"]).read_bytes()
                    if not read_large(data):
                        raise ValueError(f"the large picture of {skin!r} has to be a PNG or WebP, 64 to 1600 pixels wide "
                                         "and high, of 700 kB at most")
                    large[skin] = read_large(data), data
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.error("skins.json is not usable, so nothing changed: %s", e)
            return False
        self.all, self.large = found, large
        return True

    def allowed(self, key, use="dice"):
        return [skin for skin, (_, _, _, what, who) in self.all.items() if what == use and (who is None or key in who)]

    def dress(self, person):
        """They get the pictures they asked for, if they may have them."""
        person.skin, person.back = (wish if wish in self.allowed(person.key, use) else ""
                                    for wish, use in zip(person.wish, ("dice", "cards")))

    def tell(self, person):
        self.dress(person)
        dice, cards = ({s: about[:2] for s, about in self.all.items() if about[3] == use} for use in ("dice", "cards"))
        person.send(t="skins", large={s: digest for s, (digest, _) in self.large.items()}, skins=dice, wear=self.allowed(person.key), backs=cards, hold=self.allowed(person.key, "cards"))


# ---- people ----------------------------------------------------------------------------
class Person:
    """Someone connected."""
    def __init__(self, name, body, pips, key, device="", address=""):
        self.name, self.body, self.pips = name, body, pips
        self.key = key                          # their account; gets their seat back
        self.device, self.address = device, address
        self.games, self.can = {"dice"}, set()  # what their version can play, and what else it does
        self.wish = "", ""                      # the pictures they want on their dice and cards
        self.skin = self.back = ""              # and what they get
        self.here = True                        # False while their phone is in a pocket
        self.room = None
        self.invites = {}                       # room -> who asked them
        self.asked = {}                         # who they invited -> when
        self.out = asyncio.Queue(maxsize=400)
        self.lost = False
        self.bye = None                         # a last word before hanging up

    @property
    def playing(self):
        return self.room is not None and self.room.match is not None and not self.room.match.over

    @property
    def state(self):
        return "playing" if self.playing else "away" if not self.here else "waiting" if self.room else "lobby"

    def hang_up(self, why, again=False):
        self.lost, self.bye = True, {"t": "no", "why": why, "again": again}
        with contextlib.suppress(asyncio.QueueFull):
            self.out.put_nowait(None)           # wakes write()

    def send(self, **msg):
        try:
            self.out.put_nowait(msg)
        except asyncio.QueueFull:               # not reading; hang up
            self.lost = True


class Seat:
    def __init__(self, name, body, pips, person=None):
        self.name, self.body, self.pips = name, body, pips
        self.skin, self.back = (person.skin, person.back) if person else ("", "")
        self.person = person
        self.key = person.key if person else None       # None: a computer player
        self.cpu = person is None                       # who is playing it right now
        self.left = None                                # when their connection was lost

    def line(self):
        return [self.name, self.cpu, self.body, self.pips, self.person is not None, self.skin, self.back]


# ---- a room ------------------------------------------------------------------------------
class Room:
    game, title = "dice", "10,000"

    def __init__(self, number, rules, clock=time.monotonic, rng=None):
        self.id, self.rules, self.clock, self.rng = number, rules, clock, rng
        self.seats, self.chat = [], deque(maxlen=CHAT)
        self.match, self.game_no = None, 0
        self.log = []                           # what happened in this game, for people coming back
        self.watching = set()                   # who still sees the players being introduced
        self.throw_by = 0.0                     # when the roll-off goes on without waiting for anyone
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
            t=kind, game=self.game, g=self.game_no, room=self.id, owner=self.owner, you=seat,
            players=[s.line() for s in self.seats], rules=asdict(self.rules), **more)

    def show(self):
        for i, s in enumerate(self.seats):
            if s.person:
                self.table("lobby", i)

    def add(self, name, body, pips, person=None):
        taken, base, k = {s.name for s in self.seats}, name, 2
        while name in taken:                    # only computers; people have names of their own
            name, k = f"{base[:10]} {k}", k + 1
        self.seats.append(Seat(name, body, pips, person))

    # -- coming and going --
    def refuse(self, person):
        """Why they cannot come in, or None."""
        mine = next((s for s in self.seats if s.key == person.key), None)
        if self.game not in person.games:
            return f"Your game is too old to play {self.title}. Please update it."
        if mine:
            return "You are already in that game." if mine.person else None
        if self.match:
            return "That game has already started."
        if len(self.seats) >= MAX_PLAYERS:
            return "That game is full."
        return None

    def enter(self, person):
        """Only for someone refuse() has nothing against."""
        person.room = self
        for i, s in enumerate(self.seats):
            if s.key == person.key:             # back in their own seat
                if s.cpu:
                    s.cpu = False
                    self.note(t="back", seat=i)     # before they are here: they get it with the rest
                s.person, s.left = person, None
                if self.match:
                    self.table("start", i, **self.so_far(i))
                    self.tell(skip=person, t="away", seat=i, away=False)
                    self.tell(skip=person, t="owner", owner=self.owner)
                else:
                    self.show()
                break
        else:
            self.add(person.name, person.body, person.pips, person)
            self.show()
        self.greet(person)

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
                self.table("start", seat, **self.so_far(seat))
        elif kind == "seen":                    # the introduction of the players, or enough of it
            self.watching.discard(person)
            if self.match and self.match.step == 0 and not self.watching:
                self.ready = min(self.ready, self.clock() + PACE["start"])
                if self.game == "rummy":
                    self.match.dealt()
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
                gone.send(t="out", why="You were removed from that game.")
            elif not s.person and not self.match:
                self.seats.pop(i)
                self.show()
        elif self.match is None and kind == "rules":
            self.rules = self.read_rules(msg["rules"])
            self.show()
        elif self.match is None and kind == "computer" and len(self.seats) < MAX_PLAYERS:
            self.add("Computer", read_color(msg.get("body"), IVORY), read_color(msg.get("pips"), PIP))
            self.show()

    # -- playing --
    read_rules = staticmethod(read_rules)

    def begin(self):
        self.match = Match([s.name for s in self.seats], self.rules, self.rng)

    def so_far(self, seat):
        """What someone who comes into a game under way has to know."""
        return {"log": self.log, "off": [[i, face] for i, face in self.match.thrown.items()]}

    def start(self):
        # Whoever left the last game does not play in the next one.
        self.seats = [s for s in self.seats if s.person or s.key is None]
        if len(self.seats) < 2:
            self.match = None
            self.show()
            return
        self.game_no += 1
        self.log = []
        self.begin()
        for i, s in enumerate(self.seats):
            if s.person:
                self.table("start", i, **self.so_far(i) if self.game != "dice" else {})
        self.ready = self.clock() + PACE["start"]
        self.watching = {s.person for s in self.seats if s.person and "show" in s.person.can}
        if self.watching:                       # the players are introduced first
            self.ready += show_time(len(self.seats))[1] * PACE["show"]
            if self.game == "rummy":
                self.match.ready += show_time(len(self.seats))[1] * PACE["show"]
        self.throw_by = self.ready + THROW

    def want(self, person, seat, msg):
        match = self.match
        if not match or msg.get("g") != self.game_no:
            return
        dice, move = read_dice(msg.get("dice")), msg.get("do")
        if move == "throw" and self.game == "dice" and msg.get("n") == match.step and seat in match.to_throw:
            self.throw(seat)
        elif (msg.get("n") == match.step and match.seat == seat and not self.seats[seat].cpu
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
        self.throw_by = self.ready + THROW

    def throw(self, seat):
        """Someone's die in the roll-off. Versions that do not know this see all of them at the end."""
        self.tell(t="off", g=self.game_no, n=self.match.step, seat=seat, face=self.match.throw(seat))
        self.ready = self.clock() + PACE["throw"]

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
        if self.people:                 # with nobody watching, wait for them
            self.play_on(now)

    def play_on(self, now):
        match = self.match
        if now < self.ready:
            return
        if match.seat is None:
            for i in match.to_throw:
                s = self.seats[i]
                if s.cpu or now > self.throw_by or s.person and "throw" not in s.person.can:
                    self.throw(i)
                    return
            if not match.to_throw:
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


class RummyRoom(Room):
    game, title = "rummy", "Rummy"
    read_rules = staticmethod(read_rummy)

    def begin(self):
        self.match = RummyMatch([s.name for s in self.seats], self.rules, self.clock, self.rng)

    def so_far(self, seat):
        return {"view": self.match.view(seat, True), "n": self.match.step}

    def note(self, **msg):
        self.tell(**msg)                # a view of the game says all there is to know: nothing to remember

    @property
    def computers(self):
        return [i for i, s in enumerate(self.seats) if s.cpu]

    def want(self, person, seat, msg):
        match = self.match
        if not match or msg.get("g") != self.game_no:
            return
        self.publish(match.move(seat, msg.get("do"), msg, seat == self.owner, self.computers), person)

    def publish(self, event, person=None):
        """Tell everyone what happened, each with their own view of the cards."""
        if event is None:
            if person:
                person.send(t="redo", n=self.match.step)
            return
        for i, s in enumerate(self.seats):
            if s.person:
                s.person.send(t="rummy", g=self.game_no, n=self.match.step, ev=event, view=self.match.view(i))

    def play_on(self, now):
        event = self.match.tick(self.computers)
        if event:
            self.publish(event)


ROOMS = {room.game: room for room in (Room, RummyRoom)}


# ---- the whole place -------------------------------------------------------------------------
class Server:
    def __init__(self, code, clock=time.monotonic, rng=None, accounts=None, skins=None):
        self.accounts, self.clock, self.rng = Accounts(code, accounts, clock), clock, rng
        self.skins = Skins(skins)
        self.people, self.rooms = set(), {}
        self.chat = deque(maxlen=CHAT)          # the lobby's own
        self.next_room = 1
        self.shown = None

    # -- the lobby: always open, and everyone signed in sees who is there and what is on --
    def refresh(self):
        """Drop finished rooms, and tell everyone if anything about the lobby changed."""
        for number in [n for n, r in self.rooms.items() if r.finished]:
            del self.rooms[number]
            log.info("game %s closed", number)
        state = (sorted((p.name, p.state, p.body, p.pips) for p in self.people),
                 [(r.id, [(s.name, s.key, s.person is None) for s in r.seats], r.match is None) for r in self.rooms.values()])
        if state == self.shown:
            return
        self.shown = state
        for p in self.people:
            p.send(t="hall", people=state[0], rooms=[{
                "room": r.id, "game": r.game, "names": [s.name for s in r.seats],
                "playing": r.match is not None,
                "open": r.match is None and len(r.seats) < MAX_PLAYERS,
                "mine": any(s.key == p.key and s.person is None for s in r.seats)} for r in self.rooms.values()])

    def hear(self, person, msg):
        kind, room = msg.get("t"), person.room
        if kind == "leave":
            if room:
                room.leave(person)
            person.send(t="left")
        elif kind == "join":
            self.join(person, msg.get("room"))
        elif kind == "invite":
            self.invite(person, msg)
        elif kind == "decline":
            self.decline(person, msg.get("room"))
        elif kind == "look":
            person.body, person.pips = read_color(msg.get("body"), IVORY), read_color(msg.get("pips"), PIP)
            person.wish = read_skin(msg.get("skin")), read_skin(msg.get("back"))
            self.skins.dress(person)
        elif kind == "skin":
            if msg.get("large") is True and msg.get("id") in list(self.skins.large):
                person.send(t="skin", id=msg["id"], large=True, data=base64.b64encode(self.skins.large[msg["id"]][1]).decode())
            elif msg.get("id") in list(self.skins.all):
                person.send(t="skin", id=msg["id"], data=base64.b64encode(self.skins.all[msg["id"]][2]).decode())
        elif kind == "here":
            person.here = bool(msg.get("on"))
        elif kind == "signout":
            self.accounts.sign_out(person.key, person.device)
        elif room:
            room.hear(person, msg)
        elif kind == "create":
            self.open_room(person, msg)
        elif kind == "chat":
            text = clean(msg.get("text", ""), 200)
            if text:
                self.chat.append([person.name, text])
                for p in self.people:
                    p.send(t="says", line=[person.name, text])
        self.refresh()

    def open_room(self, person, msg):
        if len(self.rooms) >= MAX_ROOMS:
            person.send(t="note", why="There are too many games already.")
            return None
        kind = ROOMS.get(str(msg.get("game")), Room)
        rules = kind.read_rules(msg["rules"] if isinstance(msg.get("rules"), dict) else {})
        room = self.rooms[self.next_room] = kind(self.next_room, rules, self.clock, self.rng)
        self.next_room += 1
        room.enter(person)
        log.info("game %s (%s) opened by %s", room.id, room.title, person.name)
        return room

    def join(self, person, number):
        """From the lobby, or from a room where no game is going on."""
        room, old = self.rooms.get(number) if type(number) is int else None, person.room
        why = room.refuse(person) if room else "That game has closed."
        if not why and person.playing:
            why = "Leave the game you are in first."
        if why:
            person.send(t="note" if old else "out", why=why)
            return
        if old:
            old.leave(person)
        person.invites.pop(room.id, None)
        room.enter(person)

    def find(self, key):
        return next((p for p in self.people if p.key == key), None)

    def invite(self, person, msg):
        """Ask someone who is online to come and play, opening a game for it if need be."""
        name, room, now = read_user(msg.get("name")), person.room, self.clock()
        guest = self.find(key_of(name)) if name else None
        if guest is person:
            return
        if not guest:
            why = f"{name or 'That player'} is not online any more."
        elif guest.playing:
            why = f"{guest.name} is in a game right now."
        elif room and guest.room is room:
            why = f"{guest.name} is already here."
        elif room and room.match:
            why = "This game has already started."
        elif room and len(room.seats) >= MAX_PLAYERS:
            why = "This game is full."
        elif (room.game if room else msg.get("game", "dice")) not in guest.games:
            why = f"{guest.name} has to update the game first to play this."
        elif now - person.asked.get(guest.key, float("-inf")) < ASK_AGAIN:
            why = f"You have just asked {guest.name}."
        else:
            room = room or self.open_room(person, msg)
            if not room:
                return
            person.asked[guest.key], guest.invites[room.id] = now, person.key
            guest.send(t="invite", room=room.id, game=room.game, by=person.name, names=[s.name for s in room.seats])
            why = f"{guest.name} has been invited."
        person.send(t="note", why=why)

    def decline(self, person, number):
        host = self.find(person.invites.pop(number, None)) if type(number) is int else None
        if host and host.room and host.room.id == number:
            host.send(t="note", why=f"{person.name} cannot play right now.")

    def part(self, person):
        self.people.discard(person)
        if person.room:
            person.room.leave(person, lost=True)
        self.refresh()

    # -- connections --
    async def welcome(self, msg, address):
        """The person who is now here, or Refused."""
        if not isinstance(msg, dict) or msg.get("t") != "hello":
            raise Refused("That was not a 10,000 game.")
        if msg.get("p") != PROTOCOL:
            old = type(msg.get("p")) is int and msg["p"] < PROTOCOL
            raise Refused("Your game is too old for this server. Please update it." if old
                          else "This server needs to be updated first.")
        key, device, token = await self.accounts.admit(msg, address)
        old = self.find(key)
        if old:                                 # the same device again, or they moved to another one
            old.hang_up("You are playing on another device or in another window now.")
            self.part(old)
        if len(self.people) >= MAX_PEOPLE:
            raise Refused("The server is full.")
        name = self.accounts.people[key]["name"]
        person = Person(name, read_color(msg.get("body"), IVORY), read_color(msg.get("pips"), PIP), key, device, address)
        if isinstance(msg.get("games"), list):
            person.games |= {str(g) for g in msg["games"][:20]} & set(ROOMS)
        if isinstance(msg.get("can"), list):
            person.can = {str(c) for c in msg["can"][:20]}
        person.wish = read_skin(msg.get("skin")), read_skin(msg.get("back"))
        self.people.add(person)
        person.send(t="welcome", v=VERSION, games=list(ROOMS), can=["throw"], name=name, token=token)
        self.skins.tell(person)
        person.send(t="said", lines=list(self.chat))
        self.shown = None
        self.refresh()
        return person

    async def new_password(self, person, msg):
        try:
            await self.accounts.change(person.key, person.device, msg.get("old"), msg.get("new"), person.address)
            person.send(t="changed", ok=True, why="Your password is changed. Your other devices have to sign in again.")
        except Refused as e:
            person.send(t="changed", ok=False, why=e.why)

    def check_skins(self):
        if self.skins.look():
            for person in self.people:
                self.skins.tell(person)

    def check_accounts(self):
        """Take in what "reset" and "remove" did to accounts.json."""
        try:
            changed = self.accounts.look()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.error("accounts.json is not usable, so it was not read again: %s", e)
            self.accounts.seen = self.accounts.stamp()
            return
        for person in [p for p in self.people if changed and not self.accounts.signed_in(p.key, p.device)]:
            person.hang_up("Please sign in again.", again=True)
            self.part(person)

    async def talk(self, ws):
        address = ws.request.headers.get("CF-Connecting-IP") or str((ws.remote_address or ["?"])[0])
        person = writer = None
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
            try:
                person = await self.welcome(msg, address)
            except Refused as e:
                log.warning("turned away %s: %s", address, e.why)
                await asyncio.sleep(.5)
                await ws.send(json.dumps({"t": "no", "why": e.why, "again": e.again}))
                return
            log.info("%s connected", person.name)
            writer = asyncio.create_task(self.write(ws, person))
            allowance, last = TALK[0], self.clock()
            async for text in ws:
                now = self.clock()
                allowance, last = min(TALK[0], allowance + (now - last) * TALK[1]) - 1, now
                if allowance < 0 or person.lost:
                    break
                msg = json.loads(text)
                if not isinstance(msg, dict):
                    break
                if msg.get("t") == "password":
                    await self.new_password(person, msg)
                else:
                    self.hear(person, msg)
        except Refused as e:
            log.warning("%s: %s", address, e.why)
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
                await ws.send(json.dumps(person.bye))
        await ws.close()

    async def clock_work(self):
        for beat in itertools.count():
            await asyncio.sleep(.1)
            if beat % 10 == 0:
                self.check_accounts()
                self.check_skins()
            for room in list(self.rooms.values()):
                try:
                    room.tick()
                except Exception:               # one broken room must not stop the others
                    log.exception("game %s", room.id)
                    self.rooms.pop(room.id, None)
                    for person in room.people:
                        person.room = None
                        person.send(t="out", why="Something went wrong in that game, so it was closed.")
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


async def forever(port, listen, code, accounts):
    async with Server(code, accounts=accounts, skins=accounts.with_name("skins")).run(listen, port):
        log.info("10,000 server %s is listening on %s port %s", VERSION, listen, port)
        await asyncio.Event().wait()


def look_after(args, path):
    """The commands about accounts. The server may be running: it notices."""
    accounts, what, name = Accounts("", path), args[0], " ".join(args[1:])
    if what == "people" and not name:
        for who in sorted(accounts.people.values(), key=lambda who: key_of(who["name"])):
            print(f"{who['name']:14}signed in on {len(who['devices'])} device{'s' * (len(who['devices']) != 1)}")
        print(f"{len(accounts.people)} account{'s' * (len(accounts.people) != 1)}")
        return 0
    if what not in ("reset", "remove") or not name:
        print('Commands: people, reset "Name", remove "Name". Without one, the server starts.')
        return 2
    if key_of(name) not in accounts.people:
        print(f"Nobody here is called {name}.")
        return 1
    if what == "reset":
        print(f"The new password for {name} is {accounts.reset(name)}\nThey can change it in the game, under Account.")
    else:
        accounts.remove(name)
        print(f"{name} no longer has an account.")
    return 0


def main():
    home = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()
    if len(sys.argv) > 1:
        try:
            sys.exit(look_after(sys.argv[1:], home / "accounts.json"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            sys.exit(f"accounts.json is not usable: {e}")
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
        print(f"Family code, for making an account: {code}")
    try:
        asyncio.run(forever(port, listen, code, home / "accounts.json"))
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        log.error("accounts.json is not usable: %s", e)
        sys.exit(1)
    except OSError as e:
        log.error("Could not listen on port %s. Is something else using it? (%s)", port, e)
        sys.exit(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
