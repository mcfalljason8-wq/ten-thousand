"""The game server: the lobby, games, chat and dice for people playing over the internet.

    python -m tenthousand.server                    settings are in server.json beside it
    python -m tenthousand.server people             who has an account
    python -m tenthousand.server reset "Name"       a new password for someone who forgot theirs
    python -m tenthousand.server remove "Name"      take an account away
    python -m tenthousand.server chips 1000         how many chips everyone gets a day for the pro poker tables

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
import re
import secrets
import sys
import time
from collections import deque
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from . import VERSION
from .accounts import Accounts, Refused, key_of, read_user
from .domino_match import DominoMatch
from .domino_match import read_rules as read_domino
from .holdem_match import HoldemMatch
from .holdem_match import read_rules as read_holdem
from .match import MOVES, Match
from .emojis import Folder
from .gifts import Gifts
from .net import (BANNERS, IVORY, MAX_PLAYERS, PARTS, PIP, PROTOCOL, SETS, most_players, picture_for, read_banner, read_color, read_dice,
                  read_large, read_picture, read_rules, read_skin, show_time)
from .purses import DAILY, Purses
from .rummy_match import RummyMatch
from .rummy_match import read_rules as read_rummy
from .spades import PLAYERS as FOUR
from .spades_match import SpadesMatch
from .spades_match import read_rules as read_spades
from .wins import Wins

MAX_PEOPLE, MAX_ROOMS, MAX_WATCHERS = 60, 20, 20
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


SHORT = {"dice": "10,000", "rummy": "Rummy", "holdem": "Hold ’Em", "domino": "Dominoes", "spades": "Spades"}


def clean(text, limit):
    return "".join(c for c in str(text) if c.isprintable()).strip()[:limit]


# ---- pictures on the dice -----------------------------------------------------------------
class Skins:
    """What is in the folder "skins" beside the server. skins.json there says who may use what:
    {"star": {"name": "Star", "picture": "star.png", "for": ["Ann", "Bob"]}}, or "for": "everybody".
    A square picture is for dice, one shaped like a card is for the back of cards, one twice as high as wide for the back of dominoes. With "large": "star-large.webp"
    there is also a large one, for when the players are introduced and for the podium.
    avatars.json is the same for what stands next to someone's name: those pictures are square, and for nothing else.
    rewards.json has the sets that are won by beating the computer:
    {"rummy": {"easy": {"dice": "e.png", "cards": "e-cards.png", "face": "e-face.png", "bone": "e-bone.png", "dice-large": "e.webp"}}}"""
    def __init__(self, folder=None, wins=None):
        self.files = [(folder / "skins.json", None), (folder / "avatars.json", "face"), (folder / "rewards.json", "won")] if folder else []
        self.wins = wins or Wins()
        self.all, self.seen = {}, []            # skin -> (name, digest, PNG, what for, accounts or None for everybody)
        self.large = {}                         # skin -> (digest, picture)
        self.look()

    def look(self):
        """Read it again if it changed. True if it did."""
        stamp = []
        for path, _ in self.files:
            with contextlib.suppress(OSError):
                stamp.append((path, path.stat().st_mtime_ns))
        if stamp == self.seen:
            return False
        there, found, large = [path for path, _ in stamp], {}, {}
        self.seen = stamp
        for path, only in self.files:
            try:
                entries = json.loads(path.read_text("utf-8-sig")).items() if path in there else ()
                for skin, about in self.pieces(entries) if only == "won" else entries:
                    data = (path.parent / about["picture"]).read_bytes()
                    digest, who, use = read_picture(data), about["for"], picture_for(data)
                    if only == "won":           # what it is for is known
                        if not digest or use != ("dice" if about["use"] == "face" else about["use"]):
                            raise ValueError(f"the picture {about['picture']} does not have the right shape or size")
                        use = about["use"]
                    elif read_skin(skin) != skin or not digest or who != "everybody" and not isinstance(who, list) or only and use != "dice":
                        raise ValueError(f"{skin!r} needs a PNG 32 to 512 pixels wide, square{'' if only else ' or shaped like a card or a domino'}, "
                                         "and a list of names")
                    if skin in found:
                        raise ValueError(f"{skin!r} is there twice")
                    found[skin] = (str(about.get("name", skin))[:20], digest, data, use if only == "won" else only or use,
                                   None if who == "everybody" else who if only == "won" else {key_of(str(name)) for name in who})
                    if "large" in about:
                        data = (path.parent / about["large"]).read_bytes()
                        if not read_large(data):
                            raise ValueError(f"the large picture of {skin!r} has to be a PNG or WebP, 64 to 1600 pixels wide "
                                             "and high, of 700 kB at most")
                        large[skin] = read_large(data), data
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                log.error("%s is not usable, so nothing changed: %s", path.name, e)
                return False
        self.all, self.large = found, large
        return True

    def pieces(self, games):
        """The pictures of the sets, as if each stood by itself. They are for whoever has won the set."""
        for game, levels in games:
            for level, about in levels.items():
                if f"{game}-{level}" not in SETS:
                    raise ValueError(f"there is nothing called {game}, {level}")
                for use in PARTS:
                    if use in about:
                        large = {"large": about[use + "-large"]} if use + "-large" in about else {}
                        yield f"{game}-{level}-{use}", {"picture": about[use], "use": use, "for": self.wins.won[f"{game}-{level}"],
                                                        "name": about.get("name", f"{SHORT[game]} {level}"), **large}

    @property
    def sets(self):
        """Those there are pictures for."""
        return [s for s in SETS if any(f"{s}-{use}" in self.all for use in PARTS)]

    def allowed(self, key, use="dice"):
        return [skin for skin, (_, _, _, what, who) in self.all.items() if what == use and (who is None or key in who)]

    def dress(self, person):
        """They get the pictures they asked for, if they may have them."""
        person.skin, person.back, person.bone = (wish if wish in self.allowed(person.key, use) else ""
                                    for wish, use in zip(person.wish, ("dice", "cards", "bone")))
        person.face = person.face if person.face in self.allowed(person.key, "face") else ""

    def tell(self, person):
        self.dress(person)
        if "sets" in person.can:                # before the pictures: whoever knows about sets decides when to put them on
            person.send(t="sets", there=self.sets, won=self.wins.of(person.key), news=self.wins.news(person.key, self.sets))
        dice, cards, faces, bones = ({s: about[:2] for s, about in self.all.items() if about[3] == use} for use in ("dice", "cards", "face", "bone"))
        person.send(t="skins", large={s: digest for s, (digest, _) in self.large.items()}, skins=dice, wear=self.allowed(person.key),
                    backs=cards, hold=self.allowed(person.key, "cards"), faces=faces, show=self.allowed(person.key, "face"),
                    bones=bones, tops=self.allowed(person.key, "bone"))        # older versions do not look at these


class Banners:
    """What is in the folder "banners" beside the server: pictures of the games for the first screen, 16 by 9, in place of those
    that are part of the game. The name of a file says which game it is, as in "Rummy Banner.webp". While one has "Coming Soon"
    in its name, it goes before any other for that game, and the game stays closed."""
    def __init__(self, folder=None):
        self.folder, self.seen = folder, []
        self.all = {}                           # game -> (digest, whether it is still to come, picture)
        self.look()

    def look(self):
        """Read them again if something changed. True if it did."""
        try:
            files = [(p, p.stat()) for p in self.folder.iterdir() if p.suffix.lower() in (".webp", ".png", ".jpg", ".jpeg")]
        except (OSError, AttributeError):       # there is no such folder, or a file has just gone
            files = []
        stamp = sorted((p.name, about.st_size, about.st_mtime_ns) for p, about in files)
        if stamp == self.seen:
            return False
        self.seen, found = stamp, {}
        named = [(re.sub("[^a-z0-9]", "", p.stem.lower()), about.st_mtime_ns, p) for p, about in files]
        for name, _, path in sorted(named, key=lambda f: ("comingsoon" not in f[0], -f[1])):
            key = next((key for key, starts in BANNERS.items() if name.startswith(starts)), None)
            try:
                data = path.read_bytes()
            except OSError as e:                # still being copied: look again
                log.warning("%s could not be read yet: %s", path.name, e)
                self.seen = []
                continue
            if not key or not read_banner(data, key):
                log.error("%s is not a banner we can use: its name has to start with that of a game, and it has to be a WebP, PNG or "
                          "JPEG, 16 by 9 (DreadKin: 3 by 1), 320 to 2000 pixels wide, of 700 kB at most", path.name)
            elif key not in found:
                found[key] = read_banner(data, key), "comingsoon" in name, data
        if found == self.all:
            return False
        self.all = found
        log.info("banners: %s", ", ".join(key + " (coming soon)" * soon for key, (_, soon, _) in found.items()) or "none")
        return True

    def tell(self, person):
        if "banners" in person.can:
            person.send(t="banners", all={key: about[:2] for key, about in self.all.items()})


# ---- people ----------------------------------------------------------------------------
class Person:
    """Someone connected."""
    def __init__(self, name, body, pips, key, device="", address=""):
        self.name, self.body, self.pips = name, body, pips
        self.key = key                          # their account; gets their seat back
        self.device, self.address = device, address
        self.games, self.can = {"dice"}, set()  # what their version can play, and what else it does
        self.wish = "", "", ""                  # the pictures they want on their dice, cards and dominoes
        self.face = ""                          # and the avatar next to their name, or "" for a plain die
        self.skin = self.back = self.bone = ""  # and what they get
        self.here = True                        # False while their phone is in a pocket
        self.room = None
        self.invites = {}                       # room -> who asked them
        self.asked = {}                         # who they invited -> when
        self.out = asyncio.Queue(maxsize=400)
        self.lost = False
        self.bye = None                         # a last word before hanging up

    @property
    def watching(self):
        return self.room is not None and self in self.room.watchers

    @property
    def playing(self):
        return self.room is not None and self.room.match is not None and not self.room.match.over and not self.watching

    @property
    def look(self):
        """What stands next to their name: [body, pips, avatar, back of the cards]."""
        return [self.body, self.pips, self.face, self.back]

    @property
    def state(self):
        return "watching" if self.watching else "playing" if self.playing else "away" if not self.here else "waiting" if self.room else "lobby"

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
    least = 2                               # seats it takes to start
    win = earn = None                       # set by the server: a person here has beaten computers, or done something rare
    settled = False                         # that has been seen to
    extra = {}                              # what else there is to know about the table

    def __init__(self, number, rules, clock=time.monotonic, rng=None):
        self.id, self.rules, self.clock, self.rng = number, rules, clock, rng
        self.seats, self.chat = [], deque(maxlen=CHAT)
        self.match, self.game_no = None, 0
        self.log = []                           # what happened in this game, for people coming back
        self.watching = set()                   # who still sees the players being introduced
        self.watchers = []                      # people who only look on
        self.throw_by = 0.0                     # when the roll-off goes on without waiting for anyone
        self.ready = self.quiet = 0.0           # when the last move has been watched; nobody here since

    @property
    def people(self):
        return [s.person for s in self.seats if s.person]

    @property
    def full(self):
        return len(self.seats) >= most_players(self.game, self.rules)

    @property
    def owner(self):
        """The person who has been here longest runs the room."""
        return next((i for i, s in enumerate(self.seats) if s.person), None)

    def tell(self, skip=None, **msg):
        for person in self.people + self.watchers:
            if person is not skip:
                person.send(**msg)

    def table(self, kind, seat, watcher=None, **more):
        """For someone who only watches, seat is -1."""
        (watcher or self.seats[seat].person).send(
            t=kind, game=self.game, g=self.game_no, room=self.id, owner=self.owner, you=seat,
            players=[s.line() for s in self.seats], rules=asdict(self.rules), watchers=[p.name for p in self.watchers], **self.extra, **more)

    def tell_watchers(self):
        self.tell(t="watchers", names=[p.name for p in self.watchers])

    # -- looking on --
    def refuse_watcher(self, person):
        if self.game not in person.games:
            return f"Your game is too old to show {self.title}. Please update it."
        if not self.match:
            return "That game has not started yet."
        if not self.people:
            return "Everyone has left that game."
        if len(self.watchers) >= MAX_WATCHERS:
            return "Too many people are watching that game already."
        return None

    def watch(self, person):
        person.room = self
        self.watchers.append(person)
        self.table("start", -1, person, **self.so_far(None))
        self.greet(person)
        self.tell_watchers()

    def send_off(self, why):
        """There is nothing to watch any more."""
        for person in self.watchers:
            person.room = None
            person.send(t="out", why=why)
        self.watchers = []

    def show(self):
        if not self.match and self.watchers:
            self.send_off("The game you were watching is over.")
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
        if self.full:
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
        if person in self.watchers:
            self.watchers.remove(person)
            person.room = None
            self.tell_watchers()
            return
        i = next(i for i, s in enumerate(self.seats) if s.person is person)
        seat, person.room = self.seats[i], None
        seat.person = None
        if not self.people:
            self.quiet = self.clock()
        seat.left = self.clock() if lost else float("-inf")     # on purpose: no need to wait
        self.gone(i, lost)
        if not self.match:
            if not lost:
                self.seats.pop(i)
            self.show()
            return
        self.tell(t="away", seat=i, away=True)
        self.tell(t="owner", owner=self.owner)
        self.tick()

    def gone(self, i, lost):
        """Someone left their seat."""

    def note(self, **msg):
        """Tell everyone something that belongs to the game, and remember it."""
        self.tell(**msg)
        self.log.append(msg)

    # -- what people ask for --
    def hear(self, person, msg):
        kind = msg.get("t")
        seat = next((i for i, s in enumerate(self.seats) if s.person is person), None)
        if kind == "chat":
            text = clean(msg.get("text", ""), 200)
            if text:
                line = [person.name, text]
                self.chat.append(line)
                self.tell(t="chat", line=line)
        elif kind == "again" and seat is None:
            if self.match:
                self.table("start", -1, person, **self.so_far(None))
        elif seat is None:
            pass                                # whoever watches can do nothing but talk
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
                if self.game != "dice":
                    self.match.dealt()
        elif seat == self.owner:
            self.manage(kind, msg)

    def manage(self, kind, msg):
        """Things only the room's owner may do."""
        idle = self.match is None or self.match.over
        if kind == "start" and idle and len(self.seats) >= self.least:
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
            rules = self.read_rules(msg["rules"])
            if len(self.seats) <= most_players(self.game, rules):
                self.rules = rules
                self.show()
        elif self.match is None and kind == "computer" and not self.full:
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
        self.log, self.settled = [], False
        self.begin()
        for i, s in enumerate(self.seats):
            if s.person:
                self.table("start", i, **self.so_far(i) if self.game != "dice" else {})
        for person in self.watchers:
            self.table("start", -1, person, **self.so_far(None) if self.game != "dice" else {})
        self.ready = self.clock() + PACE["start"]
        self.watching = {s.person for s in self.seats if s.person and "show" in s.person.can}
        if self.watching:                       # the players are introduced first
            self.ready += show_time(len(self.seats))[1] * PACE["show"]
            if self.game != "dice":
                self.match.ready += show_time(len(self.seats))[1] * PACE["show"]
        self.throw_by = self.ready + THROW

    def settle(self):
        """Once a game has been won: a person who has beaten computers gets the set for it. Partners win together."""
        winners = self.match.game.winners
        if self.settled or not winners:
            return
        self.settled = True
        won = [self.match.game.players.index(p) for p in winners] if self.game == "dice" else winners
        if len(won) == 1 or self.game in ("domino", "spades") and any(s.key is None for i, s in enumerate(self.seats) if i not in won):
            for i in won:
                if self.seats[i].person and not self.seats[i].cpu and any(s.key is None for s in self.seats):
                    self.win(self.seats[i].person, self.game, self.rules.level)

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
        if self.match.over:
            self.settle()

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
            if s.left is not None and now - s.left >= HOLD:
                self.gave_up(i)
        if self.people:                 # with nobody watching, wait for them
            self.play_on(now)

    def gave_up(self, i):
        """They have been away for so long that they will not come back."""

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
        return {"view": self.view(seat, True), "n": self.match.step}

    def view(self, seat, everything=False):
        """A copy: the game may go on before it has been sent, and it has to show one moment."""
        return deepcopy(self.match.view(seat, everything))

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
                s.person.send(t=self.game, g=self.game_no, n=self.match.step, ev=event, view=self.view(i))
        for watcher in self.watchers:
            watcher.send(t=self.game, g=self.game_no, n=self.match.step, ev=event, view=self.view(None))
        if self.game in ("rummy", "domino", "spades"):
            self.settle()

    def play_on(self, now):
        event = self.match.tick(self.computers)
        if event:
            self.publish(event)

    def swap(self):
        """Partners sit across from each other: whoever runs the room gets the next one."""
        if self.match is None and len(self.seats) == 4:
            me = self.seats.pop(self.owner)
            self.seats = [me, *self.seats[1:], self.seats[0]]
            self.show()


class DominoRoom(RummyRoom):
    game, title = "domino", "Dominoes"
    read_rules = staticmethod(read_domino)
    lender = None                           # the account whose set is on the table: whoever opened the room, or chose its rules last
    bone = ""                               # the picture on the back of it during a game

    @property
    def extra(self):
        return {"bone": self.bone if self.match else self.lent,         # and what each of them has on the back of their own
                "tops": [s.person.bone if s.person else "" for s in self.seats]}

    @property
    def lent(self):
        return next((p.bone for p in self.people if p.key == self.lender), "")

    def enter(self, person):
        self.lender = self.lender or person.key
        super().enter(person)

    def begin(self):
        self.bone = self.lent
        self.match = DominoMatch([s.name for s in self.seats], self.rules, self.clock, self.rng)

    def manage(self, kind, msg):
        if kind != "swap":
            if kind == "rules" and self.match is None:
                self.lender = self.seats[self.owner].key
            super().manage(kind, msg)
        else:
            self.swap()


class SpadesRoom(RummyRoom):
    """Always for four: computers take the seats that are empty when it starts. Partners sit across from each other, and
    whoever runs the room chooses theirs. Until then it is the first person who came in."""
    game, title, least = "spades", "Spades", 1
    read_rules = staticmethod(read_spades)
    mate = None                             # the seat that was chosen, or False for a computer that takes an empty one
    came = 0                                # how many have come in

    def add(self, *who):
        super().add(*who)
        self.came += 1
        self.seats[-1].came = self.came

    @property
    def others(self):
        """(who is dealt with first, the rest as they came in)"""
        me = next((s for s in self.seats if s.key), self.seats[0])
        return me, sorted((s for s in self.seats if s is not me), key=lambda s: s.came)

    @property
    def partner(self):
        """The seat of the one across from whoever runs the room, or None for an empty one."""
        _, rest = self.others
        if self.mate in rest:
            return self.mate
        if self.mate is False:
            return rest[-1] if len(rest) == FOUR - 1 else None
        return next((s for s in rest if s.key), rest[0] if rest else None)

    @property
    def order(self):
        """The four seats as they will be at the table, None for those that are empty."""
        (me, rest), mate = self.others, self.partner
        left, right, *_ = [*(s for s in rest if s is not mate), None, None]
        return [me, left, mate, right]

    @property
    def extra(self):
        return {} if self.match or not self.seats else {"order": [self.seats.index(s) if s else -1 for s in self.order]}

    def show(self):
        if not self.match and self.full:    # older versions go by the seats
            self.seats = self.order
        super().show()

    def swap(self):
        if self.match is None:
            choices = [*self.others[1], *[False] * (not self.full)]
            self.mate = choices[(choices.index(self.partner or False) + 1) % len(choices)]
            self.show()

    def begin(self):
        self.match = SpadesMatch([s.name for s in self.seats], self.rules, self.clock, self.rng)

    def start(self):
        """Whoever left gives their seat to a computer, so that the others keep their partners."""
        seats = self.seats if self.match else self.order
        self.seats = [s for s in self.seats if s.person or s.key is None]
        self.seats.sort(key=seats.index)
        for i, s in enumerate(seats):
            if s not in self.seats:
                self.add("Computer", IVORY, PIP)
                self.seats.insert(i, self.seats.pop())
        while len(self.seats) < FOUR:
            self.add("Computer", IVORY, PIP)
        super().start()

    def manage(self, kind, msg):
        self.swap() if kind == "swap" else super().manage(kind, msg)


class HoldemRoom(RummyRoom):
    game, title = "holdem", "Texas Hold ’Em"
    read_rules = staticmethod(read_holdem)
    purses = tell_purse = None              # set by the server
    closing = paid = False                  # whoever runs it closes the table after this hand; the game is settled

    def begin(self):
        self.match = HoldemMatch([s.name for s in self.seats], self.rules, self.clock, self.rng)
        self.closing = self.paid = False
        self.inside = set()                 # seats of people with chips from their purse at this table
        if self.rules.pro:
            for i, s in enumerate(self.seats):
                if s.person and self.purses.sit(s.key, self.id, self.rules.chips):
                    self.inside.add(i)
                    self.tell_purse(s.key)

    def start(self):
        if self.rules.pro:
            short = [s.name for s in self.seats if s.person and self.purses.has(s.key) < self.rules.chips]
            if short:
                self.tell(t="note", why=f"{' and '.join(short)} cannot afford the buy-in of {self.rules.chips:,}.")
                return
        super().start()

    def refuse(self, person):
        why, have = super().refuse(person), self.purses.has(person.key)
        if not why and self.rules.pro and not self.match and have < self.rules.chips:
            why = f"The buy-in is {self.rules.chips:,}. You have {have:,} chips in your pro purse."
        return why

    def manage(self, kind, msg):
        if kind == "stop" and self.rules.pro and self.match and not self.match.over and self.inside:
            if not self.closing:            # nobody can take back a hand that goes badly
                self.closing = True
                self.tell(t="note", why="The table closes after this hand.")
            return
        super().manage(kind, msg)

    def want(self, person, seat, msg):
        match = self.match
        if not match or msg.get("g") != self.game_no:
            return
        do = msg.get("do")
        match.people = [i for i, s in enumerate(self.seats) if s.person]
        if do == "next" and match.people == [seat]:     # nobody else has to see how it ended
            match.next()
            return
        if do == "buy":
            event = None
            if (self.rules.pro and not self.closing and match.game.phase == "over" and not match.game.stacks[seat] and not match.over):
                if self.purses.sit(self.seats[seat].key, self.id, self.rules.chips):
                    event = match.buy(seat)
                    self.inside.add(seat)
                    self.tell_purse(self.seats[seat].key)
                else:
                    person.send(t="note", why="There are not enough chips in your purse for that.")
        else:
            event = match.act(seat, do, msg.get("to"))
        self.publish(event, person)

    def publish(self, event, person=None):
        super().publish(event, person)
        if event and self.match.game.phase == "over" and event["do"] in ("go", "quit"):
            for i in self.match.game.royals:
                if self.seats[i].person and not self.seats[i].cpu:
                    self.earn(self.seats[i].person, "royal flush")
            self.count(event["do"] == "go")

    def count(self, hand):
        """A hand is over: write down what everyone has now, and what a won game is worth."""
        game = self.match.game
        if self.rules.pro and hand:
            for i in sorted(self.inside):
                if i in game.dealt:
                    self.purses.hand(self.seats[i].key, self.id, game.stacks[i], game.won[i])
                    self.tell_purse(self.seats[i].key)
                if not game.stacks[i]:
                    self.get_up(i, 0)
            self.purses.save()
        if not game.winners or self.paid:
            return
        self.paid, won = True, game.winners[0]
        if self.rules.pro:
            if won in self.inside:
                self.get_up(won, game.stacks[won])
        elif self.seats[won].person and any(s.key is None for s in self.seats):
            self.prize(self.seats[won].person, self.rules.level)
            self.settle()

    def get_up(self, i, chips):
        """These chips go home into the purse."""
        if i in self.inside:
            self.inside.discard(i)
            self.purses.rise(self.seats[i].key, self.id, chips)
            self.tell_purse(self.seats[i].key)

    def quit(self, i):
        """In pro a seat is given up for good: the hand is folded, and the chips that are left go home."""
        if self.rules.pro and self.match and not self.match.over and i in self.inside:
            event, chips = self.match.quit(i)
            self.get_up(i, chips)
            self.publish(event)

    def gone(self, i, lost):
        if not lost:
            self.quit(i)

    def gave_up(self, i):
        self.quit(i)

    def play_on(self, now):
        match = self.match
        match.people = [i for i, s in enumerate(self.seats) if s.person]
        if self.rules.pro:
            computers = [i for i, s in enumerate(self.seats) if s.key is None]
            if match.game.phase == "over" and (self.closing or not self.inside) and now >= match.ready and not match.over:
                self.close_table("The table is closed.")
                return
            event = match.tick(computers, [i for i in self.inside if self.seats[i].cpu])
        else:
            event = match.tick(self.computers)
        if event:
            self.publish(event)

    def close_table(self, why):
        """Everyone gets up with what they had before this hand."""
        game = self.match.game
        for i in sorted(self.inside):
            self.get_up(i, game.stacks[i] + (game.put[i] if game.phase != "over" else 0))
        self.tell(t="note", why=why)
        self.match = None
        self.seats = [s for s in self.seats if s.person or s.key is None]
        self.show()

    @property
    def finished(self):
        if self.rules.pro and self.match and not self.people and not self.inside:
            return True
        return super().finished


ROOMS = {room.game: room for room in (Room, RummyRoom, HoldemRoom, DominoRoom, SpadesRoom)}


# ---- the whole place -------------------------------------------------------------------------
class Server:
    def __init__(self, code, clock=time.monotonic, rng=None, accounts=None, skins=None, purses=None, conf=None, wins=None, banners=None, emojis=None, gifts=None):
        self.accounts, self.clock, self.rng = Accounts(code, accounts, clock), clock, rng
        self.skins, self.banners, self.emojis = Skins(skins, wins), Banners(banners), Folder(emojis)
        self.purses = purses or Purses()
        self.gifts = gifts or Gifts()
        self.conf, self.conf_seen = conf, None  # server.json, where the chips of a day can be changed
        self.day = self.purses.today()
        self.looks = {}                         # name -> what stands next to it, also for those who left
        self.people, self.rooms = set(), {}
        self.chat = deque(maxlen=CHAT)          # the lobby's own
        self.next_room = 1
        self.shown = None
        self.give({key: who["day"] for key, who in self.purses.people.items()})

    # -- the lobby: always open, and everyone signed in sees who is there and what is on --
    def refresh(self):
        """Drop finished rooms, and tell everyone if anything about the lobby changed."""
        for number in [n for n, r in self.rooms.items() if r.finished]:
            room = self.rooms.pop(number)
            room.send_off("The game you were watching is over.")
            if isinstance(room, HoldemRoom) and room.rules.pro and room.match:
                for i in sorted(room.inside):   # nobody came back to this table
                    room.quit(i)
            log.info("game %s closed", number)
        self.looks.update({p.name: p.look for p in self.people})
        if len(self.looks) > 500:
            self.looks = {p.name: p.look for p in self.people}
        talking = {p.name for p in self.people} | {line[0] for line in self.chat}
        looks = {name: look for name, look in sorted(self.looks.items()) if name in talking}
        state = (sorted((p.name, p.state, p.body, p.pips) for p in self.people),
                 [(r.id, [(s.name, s.key, s.person is None) for s in r.seats], r.match is None) for r in self.rooms.values()], looks)
        if state == self.shown:
            return
        self.shown = state
        for p in self.people:
            p.send(t="hall", people=state[0], looks=looks, rooms=[{
                "room": r.id, "game": r.game, "names": [s.name for s in r.seats],
                "playing": r.match is not None, "pro": getattr(r.rules, "pro", False),
                "watch": r.match is not None and bool(r.people) and r.game in p.games,
                "open": r.match is None and not r.full,
                "mine": any(s.key == p.key and s.person is None for s in r.seats)} for r in self.rooms.values()])

    def hear(self, person, msg):
        kind, room = msg.get("t"), person.room
        if kind in ("chat", "hall") and self.emojis.locked(clean(msg.get("text", ""), 200), person.key, self.gifts):
            person.send(t="note", why="That emoji is not one of yours.")
        elif kind == "leave":
            if room:
                room.leave(person)
            person.send(t="left")
        elif kind == "join":
            self.join(person, msg.get("room"))
        elif kind == "watch":
            self.join(person, msg.get("room"), True)
        elif kind == "hall":                    # to the lobby, from wherever they are
            self.say(person, msg.get("text", ""))
        elif kind == "purse":
            self.tell_purse(person.key)
        elif kind == "cheered":
            self.purses.told(person.key, str(msg.get("month")))
        elif kind == "won":                     # a casual game on their own device
            if msg.get("game") == "holdem" and "holdem" in person.games:
                self.prize(person, str(msg.get("level")))
                self.win(person, "holdem", str(msg.get("level")))
        elif kind == "beat":                    # the same for the sets, in any game; said again until we know it
            if not self.win(person, str(msg.get("game")), str(msg.get("level"))):
                self.skins.tell(person)
        elif kind == "shown" and "emoji" in msg:
            emoji, all_ = str(msg["emoji"]), self.emojis
            self.gifts.tell(person.key, emoji, (emoji in all_.earned or emoji in all_.reveal) and all_.may(person.key, emoji, self.gifts))
        elif kind == "earn":                    # alone, on their own device; said again until we know it
            if not self.earn(person, str(msg.get("what"))):
                self.emojis.tell(person, self.gifts)
        elif kind == "shown":
            self.skins.wins.tell(person.key, str(msg.get("set")))
        elif kind == "invite":
            self.invite(person, msg)
        elif kind == "decline":
            self.decline(person, msg.get("room"))
        elif kind == "look":
            person.body, person.pips = read_color(msg.get("body"), IVORY), read_color(msg.get("pips"), PIP)
            person.wish = read_skin(msg.get("skin")), read_skin(msg.get("back")), read_skin(msg.get("bone"))
            person.face = read_skin(msg.get("face"))
            self.skins.dress(person)
            if person.key in self.purses.people:
                self.purses.come(person.key, person.name, person.look)
        elif kind == "skin":
            if msg.get("large") is True and msg.get("id") in list(self.skins.large):
                person.send(t="skin", id=msg["id"], large=True, data=base64.b64encode(self.skins.large[msg["id"]][1]).decode())
            elif msg.get("id") in list(self.skins.all):
                person.send(t="skin", id=msg["id"], data=base64.b64encode(self.skins.all[msg["id"]][2]).decode())
        elif kind == "banner":
            if msg.get("id") in list(self.banners.all):
                person.send(t="banner", id=msg["id"], data=base64.b64encode(self.banners.all[msg["id"]][2]).decode())
        elif kind == "emoji":
            self.emojis.hand(person, msg)
        elif kind == "here":
            person.here = bool(msg.get("on"))
        elif kind == "signout":
            self.accounts.sign_out(person.key, person.device)
        elif room:
            room.hear(person, msg)
        elif kind == "create":
            self.open_room(person, msg)
        elif kind == "chat":
            self.say(person, msg.get("text", ""))
        self.refresh()

    def say(self, person, text):
        text = clean(text, 200)
        if text:
            self.chat.append([person.name, text])
            for p in self.people:
                p.send(t="says", line=[person.name, text])

    # -- emojis that are only given out on some days --
    def give(self, here):
        """here: {key: a day on which they were signed in}. Returns those who were told that they got something."""
        new = self.gifts.give(self.emojis.limited, here)
        for key, emoji in new:
            name, person = self.emojis.all[emoji].name, self.find(key)
            log.info("%s got the emoji %s", key, name)
            if person and "gifts" not in person.can:
                person.send(t="note", why=f"You got an emoji that is only given out now: {name}! Update the game to use it.")
        told = {self.find(key) for key, _ in new} - {None}
        for person in told:
            self.emojis.tell(person, self.gifts)
        return told

    def earn(self, person, deed):
        """They did something rare. True if that is new."""
        if not self.gifts.did(person.key, deed):
            return False
        log.info("%s did it: %s", person.key, deed)
        for emoji, what in self.emojis.earned.items():
            if what == deed and "emojis" in person.can:
                update = "" if "earn" in person.can else " Update the game to see it in full."
                person.send(t="note", why=f"You earned an emoji: {self.emojis.all[emoji].name}!{update}")
        self.emojis.tell(person, self.gifts)
        return True

    def give_today(self):
        today = self.gifts.today().isoformat()
        return self.give({person.key: today for person in self.people}) if self.emojis.limited else set()

    # -- chips for the pro tables --
    def tell_purse(self, key):
        person = self.find(key)
        if person and "holdem" in person.games:
            self.purses.come(key, person.name, person.look)
            person.send(t="purse", **self.purses.about(key))

    def win(self, person, game, level):
        """They have beaten computers of this level. True if that is new."""
        s = self.skins.wins.add(person.key, game, level)
        if not s:
            return False
        log.info("%s won %s against %s computers", person.name, game, level)
        self.skins.tell(person)
        if s in self.skins.sets and "sets" not in person.can:
            person.send(t="note", why=f"You beat {level} computers and won new pictures: {SHORT[game]}, {level}!")
        return True

    def prize(self, person, level):
        self.purses.come(person.key, person.name, person.look)
        chips = self.purses.beat(person.key, level)
        if chips:
            person.send(t="note", why=f"First win of the day against {level} computers: {chips:,} chips for your pro purse!")
            log.info("%s beat %s computers: %s chips", person.name, level, chips)
        self.tell_purse(person.key)

    def check_day(self):
        """A new day brings new chips, and the first of the month a new race."""
        if self.day == self.purses.today():
            return
        self.day = self.purses.today()
        if self.purses.month_over:
            for room in self.rooms.values():
                if isinstance(room, HoldemRoom) and room.rules.pro and room.match:
                    room.close_table("The month is over, so everyone got their chips back and the table closed.")
            self.purses.new_month()
        for person in self.people:
            self.tell_purse(person.key)

    def check_conf(self):
        """server.json: only the chips of a day are read again while the server runs."""
        try:
            stamp = self.conf and self.conf.stat().st_mtime_ns
            if stamp == self.conf_seen:
                return
            self.conf_seen, daily = stamp, daily_chips(json.loads(self.conf.read_text("utf-8-sig")))
        except (OSError, ValueError, TypeError, AttributeError) as e:
            log.error("server.json could not be read again: %s", e)
            return
        if daily != self.purses.daily:
            self.purses.daily = daily
            for person in self.people:
                self.tell_purse(person.key)

    def open_room(self, person, msg):
        if len(self.rooms) >= MAX_ROOMS:
            person.send(t="note", why="There are too many games already.")
            return None
        kind = ROOMS.get(str(msg.get("game")), Room)
        rules = kind.read_rules(msg["rules"] if isinstance(msg.get("rules"), dict) else {})
        room = kind(self.next_room, rules, self.clock, self.rng)
        room.win, room.earn = self.win, self.earn
        if kind is HoldemRoom:
            room.purses, room.tell_purse, room.prize = self.purses, self.tell_purse, self.prize
            if rules.pro and self.purses.has(person.key) < rules.chips:
                person.send(t="note", why=f"The buy-in is {rules.chips:,}. You have {self.purses.has(person.key):,} chips in your pro purse.")
                return None
        self.rooms[self.next_room] = room
        self.next_room += 1
        room.enter(person)
        alone = msg.get("alone")                # with so many computers, and off we go
        if type(alone) is int and 0 < alone < most_players(room.game, rules) and msg.get("t") == "create":
            names = [clean(n, 12) for n in msg.get("names", [])[:alone] if isinstance(n, str) and clean(n, 12)]
            for k in range(alone):
                room.add(names[k] if k < len(names) else "Computer", IVORY, PIP)
            room.start()
        log.info("game %s (%s) opened by %s", room.id, room.title, person.name)
        return room

    def join(self, person, number, watch=False):
        """From the lobby, or from a room where no game is going on. watch: only to look on."""
        room, old = self.rooms.get(number) if type(number) is int else None, person.room
        why = "That game has closed." if not room else room.refuse_watcher(person) if watch else room.refuse(person)
        if watch and old is room and room:
            return
        if not why and person.playing:
            why = "Leave the game you are in first."
        if why:
            person.send(t="note" if old else "out", why=why)
            return
        if old:
            old.leave(person)
        person.invites.pop(room.id, None)
        (room.watch if watch else room.enter)(person)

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
        elif room and room.full:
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
        person.wish = read_skin(msg.get("skin")), read_skin(msg.get("back")), read_skin(msg.get("bone"))
        person.face = read_skin(msg.get("face"))
        self.people.add(person)
        person.send(t="welcome", v=VERSION, games=list(ROOMS), can=["throw", "watch", "hall", "pro", "sets", "banners", "emojis", "gifts", "earn"], name=name, token=token)
        self.skins.tell(person)
        self.banners.tell(person)
        if person not in self.give_today():
            self.emojis.tell(person, self.gifts)
        self.tell_purse(key)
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
        if self.banners.look():
            for person in self.people:
                self.banners.tell(person)
        if self.emojis.look():
            self.give({key: who["day"] for key, who in self.purses.people.items()})
            for person in self.people:
                self.emojis.tell(person, self.gifts)
        self.give_today()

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
                self.check_conf()
                try:
                    self.check_day()
                except Exception:
                    log.exception("the new day")
            for room in list(self.rooms.values()):
                try:
                    room.tick()
                except Exception:               # one broken room must not stop the others
                    log.exception("game %s", room.id)
                    self.rooms.pop(room.id, None)
                    self.pay_back(room)
                    for person in room.people + room.watchers:
                        person.room = None
                        person.send(t="out", why="Something went wrong in that game, so it was closed.")
            self.refresh()

    def pay_back(self, room):
        """Something broke: everyone gets what they had at that table before the hand."""
        for key, who in self.purses.people.items():
            if str(room.id) in who["at"]:
                self.purses.rise(key, room.id, who["at"][str(room.id)])
                self.tell_purse(key)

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


def daily_chips(data):
    chips = data.get("daily_chips", DAILY)
    if type(chips) is not int or not 10 <= chips <= 1_000_000:
        raise ValueError("daily_chips must be a number from 10 to 1000000")
    return chips


async def forever(port, listen, code, accounts):
    conf = accounts.with_name("server.json")
    try:
        purses = Purses(accounts.with_name("purses.json"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        log.error("purses.json is not usable: %s", e)
        sys.exit(1)
    try:
        wins = Wins(accounts.with_name("wins.json"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        log.error("wins.json is not usable: %s", e)
        sys.exit(1)
    try:
        gifts = Gifts(accounts.with_name("gifts.json"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        log.error("gifts.json is not usable: %s", e)
        sys.exit(1)
    if purses.month_over:                       # it changed while the server was off
        purses.new_month()
    server = Server(code, accounts=accounts, skins=accounts.with_name("skins"), purses=purses, conf=conf, wins=wins,
                    banners=accounts.with_name("banners"), emojis=accounts.with_name("emojis"), gifts=gifts)
    server.check_conf()
    async with server.run(listen, port):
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
    if what == "chips":
        conf = path.with_name("server.json")
        settings(conf)
        data = json.loads(conf.read_text("utf-8-sig"))
        if name:
            data["daily_chips"] = int(name.replace(",", ""))
            chips = daily_chips(data)
            conf.write_text(json.dumps(data, indent=2) + "\n", "utf-8")
        else:
            chips = daily_chips(data)
        print(f"Everyone gets {chips:,} chips a day for the pro tables.")
        return 0
    if what not in ("reset", "remove") or not name:
        print('Commands: people, reset "Name", remove "Name", chips 1000. Without one, the server starts.')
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
