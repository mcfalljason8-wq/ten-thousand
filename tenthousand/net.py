"""Playing over the internet: the player's side. No graphics in here.

The server (server.py) rolls every die and checks every move; each device then plays
the same list of moves through its own copy of the game. Messages are JSON over a
WebSocket. Anything read from the network is checked before it is used.
"""
import base64
import hashlib
import json
import queue
import re
import ssl
import threading
import time
from collections import deque
from dataclasses import asdict, fields

from . import domino_match
from .holdem_match import read_rules as read_holdem
from .rules import LEVELS, Rules
from .rummy_match import read_rules as read_rummy
from .spades import PLAYERS as FOUR
from .spades_match import read_rules as read_spades

PROTOCOL = 2            # raise when the messages or the scoring change; players must match the server
MAX_PLAYERS = 6
GAMES = {"dice": "10,000", "rummy": "Rummy", "holdem": "Texas Hold ’Em", "domino": "Dominoes", "spades": "Spades"}      # older versions only know the first ones
REWARDED = "dice", "rummy", "holdem", "domino", "spades"         # those with sets to win
SETS = {f"{game}-{level}": (game, level) for game in REWARDED for level in LEVELS}         # what there is to win: one for each level of each game
WITH_BONE = "domino", "spades"           # those whose sets all have a back for dominoes
PARTS = "cards", "dice", "face", "bone" # of a set: "holdem-easy-cards" is a picture like any other. bone: for the back of dominoes
# The pictures of the games on the first screen that a server may have instead of ours: how the names of their files start
BANNERS = {"dice": ("10000", "dice"), "rummy": ("rummy",), "holdem": ("texasholdem", "holdem"), "domino": ("domino",),
           "spades": ("spades",), "dreadkin": ("dreadkin",)}
WIDE = {"dreadkin": 3}   # those whose pictures are not 16 by 9, but this many times as wide as high
CAN = ["throw", "show", "sets", "banners", "emojis", "gifts", "earn"]     # what this version does beyond that: everyone throws their own die in the roll-off,
                            # the players are introduced before a game, and it knows about sets and banners
AGAIN = 60                  # seconds someone has to have been gone before we are told that they are here again
PICTURE = 400_000       # bytes at most for a picture on dice or cards
LARGE = 700_000         # and for the large one of it, which is shown before and after a game
IVORY, PIP = (244, 236, 217), (38, 30, 34)


# ---- checking what others send -------------------------------------------------
def read_color(value, default):
    try:
        r, g, b = (max(0, min(255, int(v))) for v in value)
        return r, g, b
    except (TypeError, ValueError, OverflowError):
        return default


def read_name(value, default="Player"):
    text = "".join(c for c in str(value) if c.isprintable()).strip()[:12]
    return text or default


def read_seat(p):
    return [read_name(p[0]), bool(p[1]), read_color(p[2], IVORY), read_color(p[3], PIP)]


def read_skin(value):
    """The name of a picture on dice or cards, or "" for none."""
    return value if isinstance(value, str) and re.fullmatch(r"[a-z0-9-]{1,20}", value) else ""


def picture_for(data):
    """What a picture is for: "dice" if it is square, "cards" if it has about the shape of a card, 5 by 7,
    "bone" if it has that of a domino, twice as high as wide.
    None if we cannot use it. It has to be a PNG, 32 to 512 pixels wide."""
    w, h = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if len(data) > PICTURE or data[:8] != b"\x89PNG\r\n\x1a\n" or not 32 <= w <= 512:
        return None
    return "dice" if w == h else "cards" if 1.3 <= h / w <= 1.6 else "bone" if 1.95 <= h / w <= 2.05 else None


def size_of(data):
    """(width, height) of a PNG, WebP or JPEG picture, or None."""
    def number(at, size, order="little"):
        return int.from_bytes(data[at:at + size], order)
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return number(16, 4, "big"), number(20, 4, "big")
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        if data[12:16] == b"VP8X":
            return 1 + number(24, 3), 1 + number(27, 3)
        if data[12:16] == b"VP8 ":
            return number(26, 2) & 0x3fff, number(28, 2) & 0x3fff
        if data[12:16] == b"VP8L":
            return 1 + (number(21, 4) & 0x3fff), 1 + (number(21, 4) >> 14 & 0x3fff)
    if data[:2] == b"\xff\xd8":
        at = 2
        while at + 9 < len(data) and data[at] == 0xff:         # from one part to the next, until the one with the size
            if 0xc0 <= data[at + 1] <= 0xcf and data[at + 1] not in (0xc4, 0xc8, 0xcc):
                return number(at + 7, 2, "big"), number(at + 5, 2, "big")
            at += 2 + number(at + 2, 2, "big")
    return None


def read_banner(data, game=""):
    """What identifies this picture of a game, or None if it is not one we can use: 16 by 9, or as wide as WIDE says."""
    w, h = size_of(data) or (0, 1)
    fits = len(data) <= LARGE and 320 <= w <= 2000 and abs(w / h / WIDE.get(game, 16 / 9) - 1) <= .045
    return hashlib.sha256(data).hexdigest()[:16] if fits else None


def read_large(data):
    """What identifies this large picture, or None if it is not one we can use."""
    w, h = size_of(data) or (0, 1)
    fits = len(data) <= LARGE and 64 <= w <= 1600 and 64 <= h <= 1600 and .5 <= w / h <= 2
    return hashlib.sha256(data).hexdigest()[:16] if fits else None


def show_time(players):
    """(how long each player is introduced, how long all of that takes) before a game, in seconds."""
    each = {2: 1.5, 3: 1.2, 4: 1.0, 5: .85}.get(players, .75)
    return each, .5 + each * players + 2.7


def read_picture(data):
    """What identifies this picture, or None if it is not one we can use."""
    return hashlib.sha256(data).hexdigest()[:16] if picture_for(data) else None


def read_rules(data):
    values = {}
    for f in fields(Rules):
        if f.name == "level":           # older versions do not send one
            values["level"] = data["level"] if data.get("level") in list(LEVELS) else "medium"
        elif f.name in data:
            v = data[f.name]
            values[f.name] = (max(50, min(2000, int(v))) if f.name == "opening_score" else bool(v))
    return Rules(**values)


def read_any(game, data):
    """The rules of whatever game."""
    return {"rummy": read_rummy, "holdem": read_holdem, "domino": domino_match.read_rules, "spades": read_spades}.get(game, read_rules)(data)


def most_players(game, rules):
    """How many can sit at a table for that."""
    return domino_match.most(rules) if game == "domino" else FOUR if game == "spades" else MAX_PLAYERS


def read_dice(value, top=5, low=0):
    if not isinstance(value, list) or len(value) > 6:
        raise ValueError("bad dice")
    if any(type(v) is not int or not low <= v <= top for v in value):
        raise ValueError("bad dice")
    return value


def read_text(value, limit):
    return "".join(c for c in str(value) if c.isprintable()).strip()[:limit]


# ---- the line to the server -------------------------------------------------------
def web_address(text):
    """What a player typed as a WebSocket address, or None. Encrypted, except to a
    plain number address or this machine, where there is no certificate to check."""
    m = re.fullmatch(r"(?:(https?|wss?)://)?([a-z0-9.-]+)(?::(\d{1,5}))?/?", text.strip().lower())
    if not m or m[3] and not 0 < int(m[3]) < 65536:
        return None
    scheme, host, port = m.groups()
    plain = scheme in ("http", "ws") or not scheme and (
        host == "localhost" or re.fullmatch(r"[\d.]+", host))
    return f"{'ws' if plain else 'wss'}://{host}{':' + port if port else ''}/"


def in_the_open(text):
    """Whether what is typed for that address could be read on the way."""
    url = web_address(text) or ""
    return url.startswith("ws://") and not re.match(r"ws://(localhost|127\.)", url)


def trusted():
    """Certificates to accept: the system's own and, as a PC only fetches those once
    something needs them, the usual public list as well."""
    context = ssl.create_default_context()
    try:
        import certifi
        context.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return context


class Online:
    """A connection to the server, kept up by its own threads. When it drops it is made
    again, and the seat in the room is taken back. The game calls poll() every frame.

    Someone signs in with a password (and the family code, to make an account) and gets a
    token; from then on, this device comes in with that."""
    CHAT = 50
    INVITED, NOTED = 120, 12                    # seconds an invitation and a note are shown

    def __init__(self, server, user, body, pips, token="", password="", code=None, skin="", back="", face="", plays=tuple(GAMES), bone=""):
        self.look_of, self.plays = (body, pips, skin, back, face, bone), plays
        self.name, self.token = user, token
        self.hello = {**self.about_us, "user": user}
        self.hello.update({"token": token} if token else {"password": password})
        if code is not None:
            self.hello["code"] = code
        self.on = self.been_on = False
        self.ended = None                       # why it is over for good
        self.signed_out = False                 # the token is no longer any good
        self.trouble = ""                       # why there is no connection right now
        self.tell("")
        self.games, self.can = {"dice"}, set()  # what the server knows, and what else it does
        self.sets = None                        # news about sets: (those there are, those we have won, those we have not been told about)
        self.skins = None                       # news about pictures: ({skin: (name, digest)}, ours for dice, for cards, next to our name, for dominoes)
        self.large = {}                         # those that also come large: {skin: digest}
        self.pictures = deque()                 # (skin, picture, whether it is the large one) that have arrived
        self.banners = None                     # news about the pictures of the games: {game: [digest, whether it is still to come]}
        self.prints = deque()                   # (game, its picture) that have arrived
        self.rooms, self.people = [], []        # the lobby: games to choose from, who is online
        self.hall_chat = deque(maxlen=self.CHAT)
        self.looks = {}                         # name -> (body, pips, avatar): what stands next to it
        self.purse = None                       # our chips for the pro tables, as the server tells it (purses.py)
        self.arrived = deque(maxlen=5)          # who has just come online
        self.met = None                         # name -> when they were last seen online; None before we know anyone
        self.emojis, self.parts = None, deque()         # news about the emojis there are, and parts of them (emojis.py)
        self.gifts = None                               # (emojis that are not for us, [(one that we got, kind, when that was or why)])
        self.deeds = set()                              # what the server knows that we have done
        self.emotes = deque(maxlen=8)                   # said just now, and perhaps an emoji: (name, text, whether in the lobby)
        self.hall_unread, self.hall_heard = 0, deque(maxlen=5)
        self.watching = False                   # we only look on in this room
        self.asked = {}                         # who we invited -> when
        self.invites = []                       # {"room", "by", "names", "at"}
        self.changed = None                     # whether a new password was taken
        self.leaving = False                    # until the server says so, ignore the old room
        self.stream, self.sels, self.chat = deque(), deque(), deque(maxlen=self.CHAT)
        self.heard, self.unread = deque(maxlen=5), 0
        self.forget_room()
        self.inbox, self.out = queue.Queue(maxsize=5000), queue.Queue()
        self.closed = threading.Event()
        self.writer = None
        self.url = web_address(server)
        if self.url:
            threading.Thread(target=self._run, daemon=True).start()
        else:
            self.ended = "That server address does not look right. It is something like game.example.com"

    @property
    def about_us(self):
        body, pips, skin, back, face, bone = self.look_of
        return {"t": "hello", "p": PROTOCOL, "body": body, "pips": pips, "skin": skin, "back": back, "face": face, "bone": bone,
                "games": list(self.plays), "can": CAN}

    def forget_room(self):
        self.room, self.players, self.rules = None, [], Rules()
        self.wearing, self.holding = [], []     # per seat: the picture on their dice, and on the back of their cards
        self.order = []
        self.bone = ""                          # the picture on the back of the dominoes on the table
        self.tops = []                          # per seat: the one on the back of their own
        self.thrown = []                        # [seat, die] in the roll-off
        self.game, self.view, self.step = "dice", None, 0     # view: the cards, in Rummy
        self.you = self.owner = -1
        self.watching, self.watchers = False, []
        self.game_no, self.log = 0, []
        for kept in (self.stream, self.sels, self.chat, self.heard):
            kept.clear()
        self.unread = 0

    def tell(self, text):
        """Something the player should read."""
        self._note = text, time.monotonic()

    @property
    def note(self):
        return self._note[0] if time.monotonic() - self._note[1] < self.NOTED else ""

    # -- background threads --
    def _run(self):
        from websockets.exceptions import InvalidHandshake, InvalidMessage, InvalidStatus
        from websockets.sync.client import connect
        pause = 1
        while not self.closed.is_set():
            why, out = "The connection was lost.", queue.Queue()
            try:
                with connect(self.url, ssl=trusted() if self.url.startswith("wss") else None, compression=None,
                             open_timeout=12, ping_interval=10, ping_timeout=12, close_timeout=1,
                             max_size=1_000_000) as ws:
                    ws.send(json.dumps(self.hello))
                    writer = threading.Thread(target=self._write, args=(ws, out), daemon=True)
                    writer.start()
                    self.writer = writer        # only now: close() may be waiting to join it
                    self.out = out
                    if self.closed.is_set():
                        out.put(None)
                    for text in ws:
                        msg = json.loads(text)
                        if msg["t"] == "welcome":
                            pause = 1
                        self.inbox.put((True, msg))
            except InvalidStatus as e:
                why = ("The server is not running right now. Try again later." if e.response.status_code >= 500
                       else "That address answered, but there is no 10,000 server there.")
            except (InvalidMessage, InvalidHandshake):
                why = "That address answered, but there is no 10,000 server there."
            except (OSError, TimeoutError):
                why = "Could not reach the server. Check the address and your internet connection."
            except Exception:                   # closed in some other way, or nonsense
                pass
            out.put(None)
            self.inbox.put((False, why))
            self.closed.wait(pause)
            pause = min(10, pause * 2)

    @staticmethod
    def _write(ws, out):
        try:
            while (msg := out.get()) is not None:
                ws.send(json.dumps(msg))
            ws.close()
        except Exception:                       # the reading side notices and deals with it
            pass

    # -- called by the game --
    def say(self, **msg):
        if self.on:
            self.out.put(msg)

    def poll(self):
        for _ in range(500):
            try:
                live, msg = self.inbox.get_nowait()
            except queue.Empty:
                break
            if self.ended:
                return
            if not live:
                self.on = self.leaving = False
                self.trouble = msg
                if not self.token:              # signing in for the first time: let them correct it
                    self.end(msg)
                continue
            try:
                self._hear(msg)
            except (ValueError, KeyError, TypeError, IndexError, OverflowError, AttributeError):
                self.end("The server sent something this version does not understand.")
        self.keep_met()
        now = time.monotonic()
        self.invites = [i for i in self.invites if now - i["at"] < self.INVITED]

    def end(self, why):
        self.ended = why
        self.close()

    def _hear(self, msg):
        kind = msg["t"]
        if kind == "welcome":
            self.on = self.been_on = True
            self.name = read_name(msg["name"])
            if msg.get("token"):
                self.token = str(msg["token"])[:100]
            self.hello = {**self.about_us, "user": self.name, "token": self.token}
            self.can = {str(c) for c in msg.get("can", [])}
            self.games = {str(g) for g in msg.get("games", ["dice"])} & set(self.plays)
            if self.room is not None:           # back after a drop
                self.say(t="watch" if self.watching else "join", room=self.room)
        elif kind == "no":
            self.signed_out = msg.get("again") is True
            self.end(read_text(msg["why"], 200))
        elif kind == "hall":
            self.rooms = [{"room": int(r["room"]), "game": str(r.get("game", "dice")), "names": [read_name(n) for n in r["names"][:MAX_PLAYERS]],
                           "playing": bool(r["playing"]), "open": bool(r["open"]), "mine": bool(r["mine"]),
                           "watch": r.get("watch") is True, "pro": r.get("pro") is True}
                          for r in msg["rooms"][:100]]
            self.rooms.sort(key=lambda r: (not r["mine"], not r["open"], r["room"]))
            self.people = [{"name": read_name(n), "state": read_text(state, 20), "body": read_color(body, IVORY),
                            "pips": read_color(pips, PIP)} for n, state, body, pips in msg["people"][:200]]
            self.people = [p for p in self.people if p["name"] != self.name]
            self.looks = {read_name(n): (read_color(look[0], IVORY), read_color(look[1], PIP), read_skin(look[2]))
                          for n, look in list(msg.get("looks", {}).items())[:600]}
            self.meet({p["name"] for p in self.people})
            still = {r["room"] for r in self.rooms if r["open"]}
            self.invites = [i for i in self.invites if i["room"] in still]
        elif kind == "said":
            self.hall_chat.clear()
            self.hall_chat.extend((read_name(n), read_text(text, 200)) for n, text in msg["lines"])
        elif kind == "says":
            line = read_name(msg["line"][0]), read_text(msg["line"][1], 200)
            self.hall_chat.append(line)
            self.emotes.append((*line, True))
            if line[0] != self.name:
                self.hall_unread += 1
                self.hall_heard.append(line)
        elif kind == "purse":
            self.purse = self.read_purse(msg)
        elif kind in ("note", "changed"):
            self.tell(read_text(msg["why"], 200))
            if kind == "changed":
                self.changed = msg["ok"] is True
        elif kind == "sets":
            self.sets = tuple([s for s in SETS if s in msg[which]] for which in ("there", "won", "news"))
        elif kind == "skins":
            skins = {read_skin(s): (read_text(name, 20), read_text(digest, 16)) 
                     for s, (name, digest) in {**msg["skins"], **msg.get("backs", {}), **msg.get("faces", {}), **msg.get("bones", {})}.items()}
            skins = {s: about for s, about in skins.items() if s and re.fullmatch("[0-9a-f]{16}", about[1])}
            self.large = {s: digest for s, digest in msg.get("large", {}).items()
                          if s in skins and re.fullmatch("[0-9a-f]{16}", str(digest))}
            self.skins = skins, *([s for s in map(read_skin, msg.get(ours, [])) if s in skins] for ours in ("wear", "hold", "show", "tops"))
        elif kind == "skin":
            self.pictures.append((read_skin(msg["id"]), base64.b64decode(msg["data"]), msg.get("large") is True))
        elif kind == "banners":
            self.banners = {key: [str(about[0]), about[1] is True] for key, about in msg["all"].items()
                            if key in BANNERS and re.fullmatch("[0-9a-f]{16}", str(about[0]))}
        elif kind == "banner":
            self.prints.append((str(msg["id"]), base64.b64decode(msg["data"])))
        elif kind == "emojis":
            from .emojis import read_all
            self.emojis = read_all(msg["all"])
        elif kind == "gifts":
            self.gifts = {str(key) for key in msg["locked"]}, [
                *((str(key), "day", read_text(when, 60)) for key, when in msg["news"]),
                *((str(key), kind, read_text(words, 60)) for key, kind, words in msg.get("awards", []) if kind in ("earned", "own"))]
            self.deeds = {str(deed) for deed in msg.get("deeds", [])}
        elif kind == "emoji":
            self.parts.append(msg)
        elif kind == "invite":
            self.invites = [i for i in self.invites if i["room"] != msg["room"]][-4:] + [{
                "room": int(msg["room"]), "game": str(msg.get("game", "dice")), "by": read_name(msg["by"]),
                "names": [read_name(n) for n in msg["names"][:MAX_PLAYERS]], "at": time.monotonic()}]
        elif kind == "left":
            self.leaving = False
        elif self.leaving:
            pass
        elif kind == "out":
            self.forget_room()
            self.tell(read_text(msg["why"], 200))
        elif kind == "chats":
            self.chat.clear()
            self.chat.extend((read_name(n), read_text(text, 200)) for n, text in msg["lines"])
        elif kind == "chat":
            line = read_name(msg["line"][0]), read_text(msg["line"][1], 200)
            self.chat.append(line)
            self.emotes.append((*line, False))
            if line[0] != self.name:
                self.heard.append(line)
                self.unread += 1
        elif kind == "sel":
            self.sels.append(msg)
        elif kind in ("lobby", "start", "act", "off", "cpu", "back", "away", "owner", "redo", "rummy", "holdem", "domino", "spades", "watchers"):
            if kind == "start" and ("log" in msg or "view" in msg):        # holds everything that was still waiting
                self.stream.clear()
            self.stream.append(msg)

    def meet(self, names):
        """Notice who has just come online. Whoever only lost their connection for a moment does not count."""
        now = time.monotonic()
        if self.met is not None:
            for name in sorted(names):
                if now - self.met.get(name, float("-inf")) > AGAIN:
                    self.arrived.append(name)
        self.met = {**(self.met or {}), **dict.fromkeys(names, now)}

    def keep_met(self):
        """Those who are here now are still here."""
        if self.on and self.met is not None:
            self.met.update(dict.fromkeys((p["name"] for p in self.people), time.monotonic()))

    @staticmethod
    def read_purse(msg):
        def ranking(rows):
            return [(read_name(row[0]), *map(int, row[1:3])) for row in rows[:20]]
        news = msg.get("news")
        return {**{k: int(msg[k]) for k in ("chips", "table", "daily", "high", "hands", "won", "pot")},
                "beat": [str(level) for level in msg["beat"]], "month": read_text(msg["month"], 7), "ranking": ranking(msg["ranking"]),
                "past": [(read_text(month, 7), read_name(n), int(chips)) for month, n, chips in msg["past"][-12:]],
                "peaks": [(read_name(n), int(chips)) for n, chips in msg.get("peaks", [])[-12:]],
                "news": news and {"month": read_text(news["month"], 7), "ranking": [
                    (read_name(n), int(chips), read_color((look or [0])[0], IVORY), read_color((look or [0, 0])[1], PIP),
                     *(map(read_skin, look[2:4]) if look else ("", ""))) for n, _, chips, look, _ in news["ranking"][:6]]}}

    def take(self, msg):
        """Take in what a message from the stream says about the room."""
        kind = msg["t"]
        if kind in ("lobby", "start"):
            players = [[*read_seat(p), bool(p[4])] for p in msg["players"]]
            you, owner = msg["you"], msg["owner"]
            if not (len(players) <= MAX_PLAYERS and type(you) is int and -(kind == "start") <= you < len(players)):
                raise ValueError("bad table")
            # Nobody runs a game while all its players are away; one can still look on.
            if kind == "start" and len(players) < 2 or type(owner) is not int and not (owner is None and you < 0):
                raise ValueError("bad table")
            self.game = msg.get("game", "dice")
            if self.game not in self.plays:
                raise ValueError("unknown game")
            self.rules, self.watching = read_any(self.game, msg["rules"]), you < 0
            self.watchers = [read_name(n) for n in msg.get("watchers", [])[:50]]
            self.log, self.view, self.step = list(msg.get("log", [])), msg.get("view"), int(msg.get("n", 0))
            order = msg.get("order")                # how they will sit in a game of Spades, -1 for a computer that is not here yet
            self.order = order if isinstance(order, list) and len(order) == 4 and all(type(i) is int and -1 <= i < len(players) for i in order) else []
            self.players, self.you, self.owner = players, you, owner
            self.wearing = [read_skin(p[5]) if len(p) > 5 else "" for p in msg["players"]]
            self.holding = [read_skin(p[6]) if len(p) > 6 else "" for p in msg["players"]]
            self.bone, tops = read_skin(msg.get("bone")), list(msg.get("tops", []))[:len(players)]
            self.tops = [read_skin(s) for s in tops] + [""] * (len(players) - len(tops))
            self.thrown = [[int(seat), read_dice([face], 6, 1)[0]] for seat, face in msg.get("off", [])]
            self.game_no, self.room = int(msg["g"]), int(msg["room"])
        elif kind == "watchers":
            self.watchers = [read_name(n) for n in msg["names"][:50]]
        elif kind == "owner":
            self.owner = msg["owner"]
        elif kind in ("cpu", "back", "away"):
            i = msg["seat"]
            if type(i) is not int or not 0 <= i < len(self.players):
                raise ValueError("bad seat")
            if kind == "away":
                self.players[i][4] = not msg["away"]
            else:
                self.players[i][1], self.players[i][4] = kind == "cpu", kind == "back"

    @property
    def runs(self):
        """Whether this player runs the room."""
        return self.room is not None and self.you == self.owner and not self.watching

    @property
    def full(self):
        return len(self.players) >= most_players(self.game, self.rules)

    @property
    def runner(self):
        """The name of whoever does."""
        ok = type(self.owner) is int and 0 <= self.owner < len(self.players)
        return self.players[self.owner][0] if ok else "someone"

    def owns(self, seat):
        return seat == self.you

    def create(self, rules, game="dice", **more):
        self.tell("")
        self.say(t="create", game=game, rules=asdict(rules), **more)

    def watch(self, room):
        self.tell("")
        self.say(t="watch", room=room)

    def join(self, room):
        self.tell("")
        self.invites = [i for i in self.invites if i["room"] != room]
        self.say(t="join", room=room)

    def invite(self, name, rules, game="dice"):
        """Opens a game with these rules if we are not in one."""
        self.asked[name] = time.monotonic()
        self.say(t="invite", name=name, game=game, rules=asdict(rules))

    def decline(self, room):
        self.invites = [i for i in self.invites if i["room"] != room]
        self.say(t="decline", room=room)

    def look(self, body, pips, skin="", back="", face="", bone=""):
        """The dice, cards and dominoes we play with, and what stands next to our name, if they changed."""
        now = tuple(body), tuple(pips), skin, back, face, bone
        if now != (tuple(self.look_of[0]), tuple(self.look_of[1]), *self.look_of[2:]):
            self.look_of = now
            self.hello = {**self.hello, "body": body, "pips": pips, "skin": skin, "back": back, "face": face, "bone": bone}
            self.say(t="look", body=body, pips=pips, skin=skin, back=back, face=face, bone=bone)

    def leave(self):
        self.leaving = self.on
        self.say(t="leave")
        self.tell("")
        self.forget_room()

    def talk(self, text, hall=False):
        """hall: to the lobby, even if we are in a game."""
        if text.strip():
            self.say(t="hall" if hall and "hall" in self.can else "chat", text=text.strip()[:200])

    @property
    def news(self):
        """How many lines there are that we have not read, here and in the lobby."""
        return self.unread + self.hall_unread

    def read(self, hall):
        """Everything said there has been seen."""
        if hall:
            self.hall_unread = 0
            self.hall_heard.clear()
        else:
            self.unread = 0
            self.heard.clear()

    def ask(self, step, move, dice):
        self.say(t="want", g=self.game_no, n=step, do=move, dice=list(dice))

    def play(self, move, **what):
        """Ask for a move in a card game."""
        self.say(t="want", g=self.game_no, do=move, **what)

    def select(self, step, dice):
        self.say(t="sel", g=self.game_no, n=step, dice=list(dice))

    def close(self):
        """Hang up once what was already said has gone out."""
        self.on = False
        self.closed.set()
        self.out.put(None)
        if self.writer:
            self.writer.join(.5)


class Feed:
    """Stands in for the random generator: hands out the server's rolls in order."""
    def __init__(self):
        self.rolls = deque()

    def randint(self, low, high):
        return self.rolls.popleft()
