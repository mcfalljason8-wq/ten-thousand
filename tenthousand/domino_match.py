"""Dominoes over the internet. DominoMatch is the game as the server keeps it: it shuffles, checks every
move and plays for the computers, and view() is all that one player may know. Seen is that view on
a player's own device, where tiles nobody showed them are only numbers from 28 up."""
from dataclasses import dataclass

from . import domino as D
from . import domino_ai as ai

CLASSIC = (244, 236, 217), (38, 30, 34), (128, 34, 36)       # tiles, pips and backs
TILES = len(D.TILES)
# Seconds to watch each move before a computer makes the next one. count: time to call points, with muggins.
PACE = {"deal": 4.3, "play": 1.2, "points": 1.7, "count": 2.6, "draw": .7, "knock": 1.2, "call": 1.0}


@dataclass
class DominoRules:
    kind: str = "fives"
    target: int = 100
    level: str = "easy"
    partners: bool = False
    muggins: bool = False
    colors: tuple = CLASSIC         # the set on the table is that of whoever opened the room


def read_rules(data):
    from .net import read_color
    kind, level, colors = data.get("kind"), data.get("level"), data.get("colors")
    colors = [*colors, None, None, None] if isinstance(colors, (list, tuple)) else [None] * 3
    return DominoRules(kind if kind in list(D.KINDS) else "fives", max(10, min(10_000, int(data.get("target", 100)))),
                       level if level in list(ai.LEVELS) else "easy", data.get("partners") is True, data.get("muggins") is True,
                       tuple(read_color(color, old) for color, old in zip(colors, CLASSIC)))


def most(rules):
    """How many can play that."""
    return max(D.KINDS[rules.kind].tiles)


def is_tile(tile):
    return type(tile) is int and 0 <= tile < TILES


class DominoMatch:
    def __init__(self, names, rules, clock, rng=None):
        self.game = D.Dominoes(names, rules.target, rules.kind, rules.partners, rules.muggins, rng)
        self.rng, self.level, self.clock = self.game.rng, ai.LEVELS[rules.level], clock
        self.step = 0
        self.dealt()

    def dealt(self):
        self.callers = []                       # [when, computer] about to count points
        self.ready = self.clock() + PACE["deal"]

    @property
    def over(self):
        return bool(self.game.winners)

    @property
    def seat(self):
        return None if self.game.phase == D.OVER else self.game.current

    # -- moves: each returns what everyone may know about it, or None if it is not allowed --
    def move(self, seat, do, msg, owner=False, computers=()):
        event = None
        if do in ("play", "draw", "knock"):
            if seat == self.seat:
                event = getattr(self, do)(msg)
        elif do == "call":
            found = self.game.call(seat)
            event = found and {"whose": found[0], "points": found[1]}
        elif do == "next" and owner:
            event = self.next()
        if event is None:
            return None
        self.step += 1
        pace = do
        if do == "play":
            pace = "count" if self.game.muggins else "points" if event["points"] else "play"
            self.notice(seat, computers)
        elif do == "call" and event["whose"] != seat:
            self.callers = []
        if pace in PACE:
            self.ready = max(self.ready if do == "call" else 0, self.clock() + PACE[pace])
        return {"do": do, "who": seat, **event}

    def notice(self, seat, computers):
        """Which computers will count the points on the table, and when."""
        game, now, rng = self.game, self.clock(), self.rng
        self.callers = []
        if game.called and seat in computers and rng.random() < self.level.honest:
            self.callers.append([now + rng.uniform(.5, 1), seat])
        if game.missed:
            self.callers += [[now + rng.uniform(*self.level.calls), k] for k in computers
                             if k not in game.side(game.missed[0]) and rng.random() < self.level.notice]

    def play(self, msg):
        tile, side, game = msg.get("tile"), msg.get("side"), self.game
        points = game.play(tile, side) if is_tile(tile) and side in D.SIDES else None
        # With muggins nobody is told that there is something to count.
        return None if points is None else {"tile": tile, "side": side, "points": 0 if game.muggins else points}

    def draw(self, msg):
        at, n = msg.get("i"), len(self.game.yard)
        at = at if type(at) is int and 0 <= at < n else n - 1
        return None if self.game.draw(at) is None else {"i": at}

    def knock(self, msg):
        return {} if self.game.knock() else None

    def next(self):
        if self.game.phase != D.OVER or self.game.winners:
            return None
        self.game.deal()
        self.dealt()
        return {}

    # -- the computers --
    def tick(self, computers):
        """One thing that happens by itself now, or None."""
        now, game = self.clock(), self.game
        if game.phase == D.OVER:
            return None
        for caller in [c for c in self.callers if now >= c[0]]:
            self.callers.remove(caller)
            event = caller[1] in computers and self.move(caller[1], "call", {})
            if event:
                return event
        if now < self.ready or game.current not in computers:
            return None
        who, play = game.current, ai.choose(game, self.rng, self.level)
        if play:
            return self.move(who, "play", {"tile": play[0], "side": play[1]}, computers=computers)
        return self.move(who, "draw" if game.can_draw else "knock", {})

    # -- what one player may know --
    def view(self, seat, everything=False):
        game = self.game
        over = game.phase == D.OVER
        seen = {"hands": [h if over or k == seat else len(h) for k, h in enumerate(game.hands)], "yard": len(game.yard),
                "line": game.line, "root": game.root, "up": game.up, "down": game.down, "spinner": game.spinner,
                "start": game.starter, "opener": None if game.rules.fives else game.opener, "now": game.current, "phase": game.phase,
                "last": game.last, "out": game.out, "blocked": game.blocked, "best": game.best if over else None,
                "scored": game.scored, "totals": game.totals}
        if everything or over:
            seen["rounds"] = game.rounds
        return seen


def number(value, below, none=False):
    if none and value is None:
        return None
    if type(value) is not int or not 0 <= value < below:
        raise ValueError("bad number")
    return value


def read_line(value):
    """Tiles on the table, each with the numbers on its two sides."""
    line = [[number(tile, TILES), number(a, 7), number(b, 7)] for tile, a, b in value]
    if any((min(a, b), max(a, b)) != D.TILES[tile] for tile, a, b in line):
        raise ValueError("bad tile")
    return line


class Seen(D.Dominoes):
    """The game as one player sees it. me None: they only watch."""
    def __init__(self, names, rules, me):
        self.names, self.target, self.kind, self.me = list(names), rules.target, rules.kind, me
        self.rules = D.KINDS[rules.kind]
        if len(names) not in self.rules.tiles:
            raise ValueError("bad table")
        self.partners = rules.partners and len(names) == 4
        self.muggins = rules.muggins and self.rules.fives
        self.rng, self.tokens, self.called, self.missed = None, TILES, None, None
        self.hands, self.yard, self.rounds, self.winners = [[] for _ in names], [], [], []

    def token(self):
        self.tokens += 1
        return self.tokens - 1

    def moves(self, p=None):
        """What others could play is not known."""
        return [(t, side) for t in self.hands[self.current if p is None else p] if t < TILES for side in self.places(t)]

    def take_in(self, view, event=None, fresh=False):
        """Bring this up to date after an event. Returns {tile: the number it had until now} for those
        that were turned over. fresh: a new hand, or coming in later."""
        n, was = len(self.names), {}
        hands, yard = view["hands"], number(view["yard"], TILES + 1)
        if len(hands) != n:
            raise ValueError("bad hands")
        hands = [number(h, TILES + 1) if type(h) is int else [number(t, TILES) for t in h] for h in hands]
        if self.me is not None and type(hands[self.me]) is int:
            raise ValueError("no hand")
        event, who = event or {}, None
        do = event.get("do")
        if do in ("play", "draw", "knock", "call"):
            who = number(event["who"], n)
        if fresh:
            self.hands, self.yard = [[] for _ in range(n)], []
        elif do == "draw":
            self.hands[who].append(self.yard.pop(number(event["i"], len(self.yard))))
        elif do == "play":
            held, tile = self.hands[who], number(event["tile"], TILES)
            if tile in held:
                held.remove(tile)
            elif held:
                was[tile] = held.pop(len(held) // 2)
        for k, h in enumerate(hands):
            held = self.hands[k]
            if type(h) is list:
                hidden = [t for t in held if t >= TILES]
                for t in h:
                    if t not in held and hidden:
                        was[t] = hidden.pop()
                self.hands[k] = h
            else:
                del held[h:]
                held += [self.token() for _ in range(h - len(held))]
        del self.yard[yard:]
        self.yard += [self.token() for _ in range(yard - len(self.yard))]
        self.line, self.up, self.down = (read_line(view[k]) for k in ("line", "up", "down"))
        self.root, self.spinner = number(view["root"], max(1, len(self.line))), number(view["spinner"], TILES, True)
        if self.spinner is not None and all(tile != self.spinner for tile, *_ in self.line) or (self.up or self.down) and self.spinner is None:
            raise ValueError("bad line")
        self.starter, self.current = number(view["start"], n), number(view["now"], n)
        self.opener, self.last = number(view["opener"], TILES, True), number(view["last"], TILES, True)
        self.out, self.best = number(view["out"], n, True), number(view["best"], n, True)
        self.phase, self.blocked = view["phase"], view["blocked"] is True
        if self.phase not in (D.PLAY, D.OVER) or self.phase == D.OVER and self.best is None:
            raise ValueError("bad phase")
        self.scored, self.totals = ([int(v) for v in view[k]] for k in ("scored", "totals"))
        if "rounds" in view:
            self.rounds = [[list(map(int, scores)) for scores in hand] for hand in view["rounds"]]
        if (len(self.scored) != n or len(self.totals) != n or any(len(r) != n or any(len(s) != 2 for s in r) for r in self.rounds)
                or self.phase == D.OVER and not self.rounds):
            raise ValueError("bad scores")
        self.winners = self.side(self.best) if self.phase == D.OVER and self.totals[self.best] >= self.target else []
        return was
