"""Network play. No graphics in here.

One PC hosts. It rolls every die and checks every move; each PC then plays the
same list of moves through its own copy of the game. Messages are JSON, one per
line. Anything read from the network is checked before it is used.
"""
import base64
import json
import queue
import secrets
import socket
import threading
import time
from collections import deque
from dataclasses import asdict, fields

from . import VERSION, update
from .rules import Rules

PORT = 47810
MAX_PLAYERS = 6
MAX_LINE = 65_536
PART = 45_000                   # bytes of an update per message
MOVES = ("rolloff", "roll", "keep", "bank", "chase")
QUERY = b'{"find": "tenthousand"}'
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


# ---- one connection --------------------------------------------------------------
class Link:
    """A socket with its own reading and writing threads, so that a slow PC or a
    window being dragged never stalls the game."""
    PING, DEAD = 3, 15          # seconds

    def __init__(self, sock, inbox):
        self.sock, self.inbox = sock, inbox
        self.out = queue.Queue(maxsize=500)
        self.open = True
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(self.DEAD)
        for job in (self._read, self._write):
            threading.Thread(target=job, daemon=True).start()

    def send(self, **msg):
        try:
            self.out.put_nowait(msg)
        except queue.Full:
            self.close()

    def close(self):
        """Hang up once everything already sent has gone out."""
        self.open = False
        try:
            self.out.put_nowait(None)
        except queue.Full:
            self.sock.close()

    def _write(self):
        try:
            while True:
                try:
                    msg = self.out.get(timeout=self.PING)
                except queue.Empty:
                    msg = {"t": "ping"}
                if msg is None:
                    self.sock.shutdown(socket.SHUT_WR)
                    time.sleep(.3)      # let the last message be read before the socket goes
                    break
                self.sock.sendall(json.dumps(msg).encode() + b"\n")
        except OSError:
            pass
        self.sock.close()

    def _read(self):
        data = b""
        try:
            while True:
                chunk = self.sock.recv(8192)
                if not chunk:
                    break
                *lines, data = (data + chunk).split(b"\n")
                if len(data) > MAX_LINE:
                    break
                for line in lines:
                    msg = json.loads(line)
                    if not isinstance(msg, dict):
                        raise ValueError("not a message")
                    if msg.get("t") != "ping":
                        self.inbox.put((self, msg))
        except (OSError, ValueError, RecursionError):
            pass
        self.close()
        self.inbox.put((self, None))


def my_address():
    """This PC's address on the local network."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))    # picks a route; sends nothing
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


# ---- the hosting PC ------------------------------------------------------------------
class Host:
    is_host = True

    def __init__(self, players, rules, bind="", port=PORT, package=None):
        self.package = package                  # signed exe that older copies may fetch
        self.updating = {}                      # link -> deadline
        self.players = [list(p) for p in players]
        self.links = [None] * len(players)      # None: played on this PC
        self.rules = rules
        self.playing = False
        self.game_no = 0
        self.inbox = queue.Queue(maxsize=2000)
        self.wants, self.sels, self.gone = deque(), deque(), deque()
        self.waiting = {}                       # link -> deadline to introduce itself
        self.fresh = queue.Queue()
        self.id = secrets.token_hex(8)
        self.closed = False
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.finder = None
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self.server.bind((bind, port))
            self.server.listen(8)
        except OSError:
            self.server.close()
            raise
        self.port = self.server.getsockname()[1]
        if package is None:
            threading.Thread(target=self._pack, daemon=True).start()
        threading.Thread(target=self._accept, daemon=True).start()
        try:                                    # without this, joining by address still works
            self.finder = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.finder.bind((bind, port))
            self.find_port = self.finder.getsockname()[1]
            threading.Thread(target=self._answer, daemon=True).start()
        except OSError:
            self.finder.close()

    # -- background threads --
    def _pack(self):
        self.package = update.own_package()

    def _accept(self):
        while not self.closed:
            try:
                sock, _ = self.server.accept()
            except OSError:
                return
            if self.fresh.qsize() + len(self.waiting) > 10:
                sock.close()
                continue
            self.fresh.put(Link(sock, self.inbox))

    def _answer(self):
        """Reply to PCs looking for a game."""
        while not self.closed:
            try:
                data, who = self.finder.recvfrom(256)
                if data == QUERY:
                    self.finder.sendto(json.dumps({
                        "game": "tenthousand", "v": VERSION, "id": self.id, "port": self.port,
                        "name": self.players[0][0] if self.players else "", "players": len(self.players),
                        "offer": self.package is not None,
                        "open": not self.playing and len(self.players) < MAX_PLAYERS}).encode(), who)
            except OSError:
                if self.closed:
                    return
                time.sleep(.05)                 # Windows reports a vanished asker here

    # -- called by the game every frame --
    def poll(self):
        while not self.fresh.empty():
            self.waiting[self.fresh.get()] = time.monotonic() + 10
        for group in (self.waiting, self.updating):
            for link, deadline in list(group.items()):
                if time.monotonic() > deadline:
                    link.close()
                    del group[link]
        for _ in range(200):
            try:
                link, msg = self.inbox.get_nowait()
            except queue.Empty:
                return
            if msg is None:
                self.waiting.pop(link, None)
                self.updating.pop(link, None)
                self._drop(link)
            elif link in self.waiting:
                del self.waiting[link]
                self._join(link, msg)
            elif link in self.updating:
                self._serve(link, msg)
            elif link in self.links and self.playing and msg.get("g") == self.game_no:
                seat = self.links.index(link)
                if msg.get("t") == "want":
                    self.wants.append((seat, msg))
                elif msg.get("t") == "sel":
                    self.sels.append((seat, msg))

    def _join(self, link, msg):
        why = None
        if msg.get("t") != "hello":
            why = "That was not a 10,000 game."
        elif update.newer(VERSION, msg.get("v")):
            why = f"The host has a newer version, {VERSION}. You need the same one to join."
            if self.package and len(self.updating) < 5:
                link.send(t="no", why=why, v=VERSION, offer=len(self.package))
                self.updating[link] = time.monotonic() + 120
                return
        elif update.newer(msg.get("v"), VERSION):
            why = f"The host has an older version, {VERSION}. Host the game yourself and they can update from you."
        elif msg.get("v") != VERSION:
            why = f"The host has version {VERSION}. Everyone needs the same version."
        elif self.playing:
            why = "That game has already started."
        elif len(self.players) >= MAX_PLAYERS:
            why = "That game is full."
        if why:
            link.send(t="no", why=why)
            link.close()
            return
        name, taken = read_name(msg.get("name")), {p[0] for p in self.players}
        base, k = name, 2
        while name in taken:
            name, k = f"{base[:10]} {k}", k + 1
        self.players.append([name, False, read_color(msg.get("body"), IVORY), read_color(msg.get("pips"), PIP)])
        self.links.append(link)
        self.sync()

    # The three update messages must stay as they are: old versions rely on them.
    #   no {v, offer: size}  ->  get {at}  ->  part {at, data}
    def _serve(self, link, msg):
        """Send an older copy a piece of this version."""
        at = msg.get("at")
        if msg.get("t") == "get" and type(at) is int and 0 <= at < len(self.package):
            data = base64.b64encode(self.package[at:at + PART]).decode()
            link.send(t="part", at=at, data=data)
            self.updating[link] = time.monotonic() + 120

    def _drop(self, link):
        if link not in self.links:
            return
        seat = self.links.index(link)
        if self.playing:                        # the computer plays on for them
            self.links[seat] = None
            self.players[seat][1] = True
            self.gone.append(seat)
            self.tell(t="cpu", seat=seat)
        else:
            self.remove(seat)

    def remove(self, seat):
        link = self.links.pop(seat)
        self.players.pop(seat)
        if link:
            link.send(t="no", why="The host removed you from the game.")
            link.close()
        self.sync()

    def tell(self, **msg):
        for link in self.links:
            if link:
                link.send(**msg)

    def _table(self, kind):
        for seat, link in enumerate(self.links):
            if link:
                link.send(t=kind, g=self.game_no, players=self.players, rules=asdict(self.rules), you=seat)

    def sync(self):
        self._table("lobby")

    def start(self):
        self.playing = True
        self.game_no += 1
        for q in (self.wants, self.sels, self.gone):
            q.clear()
        self._table("start")

    def to_lobby(self):
        self.playing = False
        self.sync()

    def owns(self, seat):
        return self.links[seat] is None

    def ask(self, step, move, dice):
        self.wants.append((None, {"n": step, "do": move, "dice": list(dice)}))

    def select(self, step, dice, skip=None):
        for seat, link in enumerate(self.links):
            if link and seat != skip:
                link.send(t="sel", g=self.game_no, n=step, dice=list(dice))

    def refuse(self, seat, step):
        if seat is not None and self.links[seat]:
            self.links[seat].send(t="redo", n=step)

    def close(self):
        self.closed = True
        self.server.close()
        if self.finder:
            self.finder.close()
        for link in [*self.links, *self.waiting, *self.updating]:
            if link:
                link.close()


# ---- a joining PC ------------------------------------------------------------------------
class Client:
    is_host = False

    def __init__(self, address, name, body, pips):
        self.address = address.strip()
        self.offer = None                       # (version, size) the host can send us
        self.got = None                         # what has arrived of it
        self.package = None                     # all of it, not yet checked
        self.hello = {"t": "hello", "v": VERSION, "name": name, "body": body, "pips": pips}
        self.players, self.rules, self.you, self.game_no = [], Rules(), -1, 0
        self.stream, self.sels = deque(), deque()
        self.inbox = queue.Queue(maxsize=2000)
        self.link = None
        self.ended = None                       # why the connection is over
        self.closed = False
        host, _, port = address.strip().partition(":")
        if not host or port and not (port.isdigit() and 0 < int(port) < 65536):
            self.ended = "That address does not look right. Try something like 192.168.1.20"
            return
        threading.Thread(target=self._connect, args=(host, int(port or PORT)), daemon=True).start()

    def _connect(self, host, port):
        try:
            sock = socket.create_connection((host, port), timeout=6)
        except (OSError, UnicodeError):
            self.ended = (f"Could not reach {host}. Check the address, and that the host allowed "
                          "the game through Windows Firewall.")
            return
        link = Link(sock, self.inbox)
        link.send(**self.hello)
        self.link = link
        if self.closed:
            link.close()

    def poll(self):
        for _ in range(200):
            try:
                _, msg = self.inbox.get_nowait()
            except queue.Empty:
                return
            if msg is None:
                self.ended = self.ended or "The host closed the game, or the connection was lost."
            elif msg.get("t") == "no" and self._offered(msg):
                pass
            elif msg.get("t") == "part":
                self._part(msg)
            elif msg.get("t") == "no":
                self.ended = "".join(c for c in str(msg.get("why")) if c.isprintable())[:120]
            elif msg.get("t") == "sel":
                self.sels.append((None, msg))
            elif msg.get("t") in ("lobby", "start", "act", "cpu", "redo"):
                self.stream.append(msg)

    # -- updating --
    def _offered(self, msg):
        version, size = msg.get("v"), msg.get("offer")
        if (update.FROZEN and update.newer(version, VERSION) and type(size) is int
                and 0 < size <= update.MAX_SIZE):
            self.offer = version, size
            return True
        return False

    def fetch(self):
        """Start downloading. Only call this once the player has agreed."""
        self.got, self.wanted = bytearray(), 0
        self._ask_more()

    def _ask_more(self):
        while self.wanted < self.offer[1] and self.wanted - len(self.got) < 16 * PART:
            self.link.send(t="get", at=self.wanted)
            self.wanted += PART

    def _part(self, msg):
        if self.got is None or self.package or self.ended:
            return
        at, size = len(self.got), self.offer[1]
        try:
            data = base64.b64decode(msg["data"], validate=True)
        except (KeyError, ValueError, TypeError):
            data = b""
        if msg.get("at") != at or len(data) != min(PART, size - at):
            self.ended = "The download was damaged. Nothing was changed."
            return
        self.got += data
        if len(self.got) == size:
            self.package = bytes(self.got)
        else:
            self._ask_more()

    def load(self, msg):
        """Take in the players and rules of a lobby or start message."""
        players = [read_seat(p) for p in msg["players"]]
        you = msg["you"]
        if not (len(players) <= MAX_PLAYERS and type(you) is int and 0 <= you < len(players)):
            raise ValueError("bad table")
        if msg["t"] == "start" and len(players) < 2:
            raise ValueError("bad table")
        self.rules = read_rules(msg["rules"])
        self.players, self.you, self.game_no = players, you, int(msg["g"])

    def owns(self, seat):
        return seat == self.you

    def ask(self, step, move, dice):
        self.link.send(t="want", g=self.game_no, n=step, do=move, dice=list(dice))

    def select(self, step, dice):
        self.link.send(t="sel", g=self.game_no, n=step, dice=list(dice))

    def close(self):
        self.closed = True
        if self.link:
            self.link.close()


class Finder:
    """Looks for games on the local network."""
    def __init__(self, targets=None, port=PORT):
        self.found = {}                         # game id -> details
        self.closed = False
        self.targets, self.port = targets, port
        threading.Thread(target=self._run, daemon=True).start()

    def _sockets(self):
        """One per network card, as a broadcast only leaves through one of them."""
        try:
            cards = socket.gethostbyname_ex(socket.gethostname())[2]
        except OSError:
            cards = []
        for card in (cards or [""]) if self.targets is None else [""]:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.bind((card, 0))
                s.settimeout(.3)
                yield s
            except OSError:
                s.close()

    def _run(self):
        while not self.closed:
            socks = list(self._sockets())
            for s in socks:
                for target in self.targets or ["255.255.255.255"]:
                    try:
                        s.sendto(QUERY, (target, self.port))
                    except OSError:
                        pass
            end = time.monotonic() + 1.5
            while socks and time.monotonic() < end and not self.closed:
                for s in socks:
                    try:
                        self._heard(*s.recvfrom(2048))
                    except OSError:
                        pass
            for s in socks:
                s.close()
            if not socks:
                time.sleep(1)

    def _heard(self, data, who):
        try:
            msg = json.loads(data)
            if msg["game"] != "tenthousand" or len(self.found) > 50:
                return
            self.found[str(msg["id"])[:32]] = {
                "address": f"{who[0]}:{int(msg['port'])}", "name": read_name(msg["name"], "Someone"),
                "players": int(msg["players"]), "open": bool(msg["open"]),
                "same": msg["v"] == VERSION,
                "version": msg["v"] if update.number(msg["v"]) else "?",
                "update": bool(msg.get("offer")) and update.newer(msg["v"], VERSION),
                "seen": time.monotonic()}
        except (ValueError, KeyError, TypeError, RecursionError):
            pass

    def games(self):
        now = time.monotonic()
        return sorted((g for g in list(self.found.values()) if now - g["seen"] < 5), key=lambda g: g["name"])

    def close(self):
        self.closed = True


class Feed:
    """Stands in for the random generator: hands out the host's rolls in order."""
    def __init__(self):
        self.rolls = deque()

    def randint(self, low, high):
        return self.rolls.popleft()
