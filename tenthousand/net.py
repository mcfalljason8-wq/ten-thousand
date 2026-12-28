"""Playing over the internet: the player's side. No graphics in here.

The server (server.py) rolls every die and checks every move; each device then plays
the same list of moves through its own copy of the game. Messages are JSON over a
WebSocket. Anything read from the network is checked before it is used.
"""
import json
import queue
import re
import ssl
import threading
from collections import deque
from dataclasses import asdict, fields

from .rules import Rules

PROTOCOL = 1            # raise when the messages or the scoring change; players must match the server
MAX_PLAYERS = 6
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


def read_rules(data):
    values = {}
    for f in fields(Rules):
        if f.name in data:
            v = data[f.name]
            values[f.name] = (max(50, min(2000, int(v))) if f.name == "opening_score" else bool(v))
    return Rules(**values)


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
    again, and the seat in the room is taken back. The game calls poll() every frame."""
    CHAT = 50

    def __init__(self, server, code, key, name, body, pips):
        self.hello = {"t": "hello", "p": PROTOCOL, "code": code, "key": key, "name": name,
                      "body": body, "pips": pips}
        self.on = self.been_on = False
        self.ended = None                       # why it is over for good
        self.note = ""                          # something the player should read
        self.rooms = []                         # the list to choose from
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

    def forget_room(self):
        self.room, self.players, self.rules = None, [], Rules()
        self.you = self.owner = -1
        self.game_no, self.log = 0, []
        for kept in (self.stream, self.sels, self.chat, self.heard):
            kept.clear()
        self.unread = 0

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
                    self.writer = threading.Thread(target=self._write, args=(ws, out), daemon=True)
                    self.writer.start()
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
                return
            if self.ended:
                return
            if not live:
                self.on = self.leaving = False
                if not self.been_on:
                    self.end(msg)
                continue
            try:
                self._hear(msg)
            except (ValueError, KeyError, TypeError, IndexError, OverflowError, AttributeError):
                self.end("The server sent something this version does not understand.")

    def end(self, why):
        self.ended = why
        self.close()

    def _hear(self, msg):
        kind = msg["t"]
        if kind == "welcome":
            self.on = self.been_on = True
            if self.room is not None:           # back after a drop
                self.say(t="join", room=self.room)
        elif kind == "no":
            self.end(read_text(msg["why"], 200))
        elif kind == "hall":
            self.leaving = False
            self.rooms = [{"room": int(r["room"]), "names": [read_name(n) for n in r["names"][:MAX_PLAYERS]],
                           "playing": bool(r["playing"]), "open": bool(r["open"]), "mine": bool(r["mine"])}
                          for r in msg["rooms"][:100]]
            self.rooms.sort(key=lambda r: (not r["mine"], not r["open"], r["room"]))
        elif self.leaving:
            pass
        elif kind == "out":
            self.forget_room()
            self.note = read_text(msg["why"], 200)
        elif kind == "chats":
            self.chat.clear()
            self.chat.extend((read_name(n), read_text(text, 200)) for n, text in msg["lines"])
        elif kind == "chat":
            line = read_name(msg["line"][0]), read_text(msg["line"][1], 200)
            self.chat.append(line)
            if not (0 <= self.you < len(self.players) and line[0] == self.players[self.you][0]):
                self.heard.append(line)
                self.unread += 1
        elif kind == "sel":
            self.sels.append(msg)
        elif kind in ("lobby", "start", "act", "cpu", "back", "away", "owner", "redo"):
            if kind == "start" and "log" in msg:        # holds everything that was still waiting
                self.stream.clear()
            self.stream.append(msg)

    def take(self, msg):
        """Take in what a message from the stream says about the room."""
        kind = msg["t"]
        if kind in ("lobby", "start"):
            players = [[*read_seat(p), bool(p[4])] for p in msg["players"]]
            you, owner = msg["you"], msg["owner"]
            if not (len(players) <= MAX_PLAYERS and type(you) is int and 0 <= you < len(players)):
                raise ValueError("bad table")
            if kind == "start" and len(players) < 2 or type(owner) is not int:
                raise ValueError("bad table")
            self.rules, self.log = read_rules(msg["rules"]), list(msg.get("log", []))
            self.players, self.you, self.owner = players, you, owner
            self.game_no, self.room = int(msg["g"]), int(msg["room"])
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
        return self.room is not None and self.you == self.owner

    @property
    def runner(self):
        """The name of whoever does."""
        ok = type(self.owner) is int and 0 <= self.owner < len(self.players)
        return self.players[self.owner][0] if ok else "someone"

    def owns(self, seat):
        return seat == self.you

    def create(self, rules):
        self.note = ""
        self.say(t="create", rules=asdict(rules))

    def join(self, room):
        self.note = ""
        self.say(t="join", room=room)

    def leave(self):
        self.leaving = self.on
        self.say(t="leave")
        self.note = ""
        self.forget_room()

    def talk(self, text):
        if text.strip():
            self.say(t="chat", text=text.strip()[:200])

    def ask(self, step, move, dice):
        self.say(t="want", g=self.game_no, n=step, do=move, dice=list(dice))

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
