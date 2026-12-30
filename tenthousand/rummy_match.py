"""Rummy over the internet. RummyMatch is the game as the server keeps it: it deals, checks every
move and plays for the computers, and view() is all that one player may know. Seen is that view on
a player's own device, where cards nobody showed them are only numbers from 52 up."""
from dataclasses import dataclass

from . import rummy as R
from . import rummy_ai as ai

# Seconds to watch each move before a computer makes the next one.
PACE = {"deal": .06, "draw": 1.2, "take": 1.2, "lay": 1.1, "discard": 1.5, "call": 1.0, "reveal": 5.0, "think": 1.0}


@dataclass
class RummyRules:
    target: int = 500
    level: str = "easy"
    sudden: bool = False


def read_rules(data):
    level = data.get("level")
    return RummyRules(max(50, min(100_000, int(data.get("target", 500)))),
                      level if level in list(ai.LEVELS) else "easy", data.get("sudden") is True)


def is_card(card):
    return type(card) is int and 0 <= card < 52


class RummyMatch:
    def __init__(self, names, rules, clock, rng=None):
        self.game = R.Rummy(names, rules.target, rng, rules.sudden)
        self.rng, self.level, self.clock = self.game.rng, ai.LEVELS[rules.level], clock
        self.step = 0
        self.dealt()

    def dealt(self):
        self.duel = None
        self.callers = []                       # [when, computer] about to call a rummy
        self.ready = self.clock() + PACE["deal"] * (7 * len(self.game.names) + 17)

    @property
    def over(self):
        return bool(self.game.winners)

    @property
    def seat(self):
        return None if self.game.phase == R.OVER else self.game.current

    # -- moves: each returns what everyone may know about it, or None if it is not allowed --
    def move(self, seat, do, msg, owner=False, computers=()):
        event = None
        if do in ("draw", "take", "lay", "discard"):
            if seat == self.seat:
                event = getattr(self, do)(msg)
        elif do == "call":
            event = self.call(seat, msg.get("card"))
        elif do == "pick":
            if self.duel and self.duel.pick(seat, msg.get("i")):
                event = {}
        elif do in ("next", "sudden") and owner:
            event = getattr(self, do)()
        if event is None:
            return None
        self.step += 1
        if do == "discard":
            now = self.clock()
            self.callers = [[now + self.rng.uniform(*self.level.calls), k] for k in computers
                            if self.game.can_call(k) and self.rng.random() < self.level.notice]
        if do in PACE:
            self.ready = max(self.ready if do == "call" else 0, self.clock() + PACE[do])
        if self.duel and self.duel.done and self.turn is None:
            self.turn = self.clock() + PACE["reveal"]
        return {"do": do, "who": seat, **event}

    def draw(self, msg):
        if self.game.phase != R.DRAW:
            return None
        empty = not self.game.deck
        self.game.draw()
        return {"empty": empty}

    def take(self, msg):
        card, path = msg.get("card"), self.game.path
        cards = self.game.take(path.index(card)) if is_card(card) and card in path else []
        if cards:
            self.callers = []
        return {"cards": cards} if cards else None

    def lay(self, msg):
        cards, to, runs = msg.get("cards"), msg.get("to"), self.game.runs
        if (not isinstance(cards, list) or len(cards) > 13 or not all(map(is_card, cards))
                or not (to is None or type(to) is int and 0 <= to < len(runs))):
            return None
        killed = to is not None and runs[to].kind == "set"
        return {"cards": cards, "new": to is None, "killed": killed} if self.game.lay(cards, to) else None

    def discard(self, msg):
        card = msg.get("card")
        return {"card": card} if is_card(card) and self.game.discard(card) else None

    def call(self, seat, card):
        if not self.game.path or card != self.game.path[-1] or self.game.call(seat) is None:
            return None
        self.callers = []
        return {"card": card}

    def next(self):
        game = self.game
        if game.phase != R.OVER or game.winners or game.tied and game.sudden:
            return None
        game.deal()
        self.dealt()
        return {}

    def sudden(self):
        if not (self.game.sudden and self.game.tied) or self.duel:
            return None
        self.duel = R.SuddenDeath(self.game.tied, self.rng)
        self.new_cards()
        return {}

    def new_cards(self):
        self.turn = None                        # when the cards have been seen by everyone
        self.thinking = {p: self.clock() + PACE["think"] * self.rng.uniform(1.2, 3.2) for p in self.duel.players}

    # -- the computers --
    def tick(self, computers):
        """One thing that happens by itself now, or None."""
        now, game = self.clock(), self.game
        for due, k in self.callers:
            if now >= due and k in computers and game.can_call(k):
                return self.move(k, "call", {"card": game.path[-1]})
        if self.duel and game.champion is None:
            return self.tick_duel(now, computers)
        if game.phase == R.OVER or now < self.ready or game.current not in computers:
            return None
        who = game.current
        if game.phase == R.DRAW:
            at = ai.choose_draw(game, self.level)
            return self.move(who, "draw", {}) if at is None else self.move(who, "take", {"card": game.path[at]})
        if play := ai.choose_play(game, self.rng, self.level):
            return self.move(who, "lay", {"cards": list(play[0]), "to": play[1]})
        return self.move(who, "discard", {"card": ai.choose_discard(game, self.level)}, computers=computers)

    def tick_duel(self, now, computers):
        duel = self.duel
        for p in duel.players:
            if p in computers and p not in duel.picks and now >= self.thinking[p]:
                return self.move(p, "pick", {"i": self.rng.randrange(3)})
        if not duel.done or now < self.turn:
            return None
        self.step += 1
        if len(duel.best) == 1:
            self.game.champion = duel.best[0]
            return {"do": "won", "who": self.game.champion}
        duel.again()
        self.new_cards()
        return {"do": "again", "who": None}

    # -- what one player may know --
    def view(self, seat, everything=False):
        game, duel = self.game, self.duel
        over = game.phase == R.OVER
        seen = {"hands": [h if over or k == seat else len(h) for k, h in enumerate(game.hands)],
                "deck": len(game.deck), "path": game.path,
                "runs": [[run.kind, run.cards, [run.owner[c] for c in run.cards]] for run in game.runs],
                "dealer": game.dealer, "now": game.current, "phase": game.phase, "must": game.must,
                "taken": game.taken[0] if len(game.taken) == 1 else None, "picked": list(game.taken),      # older ones know the first
                "rummy": game.rummy_by, "out": game.out, "totals": game.totals, "champion": game.champion,
                "floating": game.floating, "duel": None}
        if everything or over:
            seen["rounds"] = game.rounds
        if duel:
            seen["duel"] = {"players": duel.players, "picks": [[p, i] for p, i in duel.picks.items()],
                            "cards": [[p, duel.cards[p][i]] for p, i in duel.picks.items()] if duel.done else []}
        return seen


def number(value, below, none=False):
    if none and value is None:
        return None
    if type(value) is not int or not 0 <= value < below:
        raise ValueError("bad number")
    return value


def card_list(value):
    if not isinstance(value, list) or not all(map(is_card, value)) or len(set(value)) != len(value):
        raise ValueError("bad cards")
    return list(value)


class Seen(R.Rummy):
    """The game as one player sees it."""
    def __init__(self, names, rules, me):
        self.names, self.target, self.sudden, self.me = list(names), rules.target, rules.sudden, me
        self.rng, self.tokens, self.duel = None, 52, None
        self.hands, self.deck, self.path, self.runs = [[] for _ in names], [], [], []
        self.shown = [[] for _ in names]
        self.rounds, self.quiet = [], 0

    def token(self):
        self.tokens += 1
        return self.tokens - 1

    def take_in(self, view, who=None, fresh=False):
        """Bring this up to date after a move by who. Returns {card: the card it was until now} for
        cards that were turned over or away. fresh: a new deal, or coming in later."""
        n, was = len(self.names), {}
        hands, path, count = view["hands"], card_list(view["path"]), number(view["deck"], 53)
        runs = []
        for kind, cards, owners in view["runs"]:
            if kind not in ("set", "series") or len(owners) != len(cards):
                raise ValueError("bad run")
            runs.append(R.Run(kind, card_list(cards), {c: number(p, n) for c, p in zip(cards, owners)}))
        if len(hands) != n:
            raise ValueError("bad hands")
        hands = [number(h, 53) if type(h) is int else card_list(h) for h in hands]
        mine = [] if self.me is None else hands[self.me]       # me None: we only watch
        if type(mine) is int:
            raise ValueError("no hand")
        if fresh:
            self.deck = [self.token() for _ in range(count)]
            self.hands = [[self.token() for _ in range(h)] if type(h) is int else h for h in hands]
        else:
            before = {*self.path, *(self.hands[self.me] if self.me is not None else ()), *(c for run in self.runs for c in run.cards)}
            drawn = [self.deck.pop() for _ in range(len(self.deck) - count)]
            now = {*path, *mine, *(c for run in runs for c in run.cards)}
            theirs = self.hands[who] if who is not None and who != self.me else []
            for card in sorted(now - before):               # turned up: from the deck, or from the hand of who played it
                source = drawn if card in mine else theirs
                if source:
                    was[card] = source.pop()
            gone = [c for c in self.path if c not in now]   # picked up by someone else
            for k, h in enumerate(hands):
                if k == self.me:
                    self.hands[k] = h
                elif type(h) is list:                       # the round is over: all cards on the table
                    old = [c for c in self.hands[k] if c not in h]
                    was.update({c: old.pop() for c in h if c not in self.hands[k] and old})
                    self.hands[k] = h
                else:
                    held = self.hands[k]
                    while len(held) < h:
                        if gone:
                            held.append(self.token())
                            was[held[-1]] = gone.pop()
                        else:
                            held.append(drawn.pop() if drawn else self.token())
                    del held[h:]
            while len(self.deck) < count:
                self.deck.append(self.token())
        self.path, self.runs = path, runs
        self.dealer, self.current = number(view["dealer"], n), number(view["now"], n)
        self.phase = view["phase"]
        if self.phase not in (R.DRAW, R.PLAY, R.OVER):
            raise ValueError("bad phase")
        self.must, taken = (number(view[k], 52, True) for k in ("must", "taken"))
        self.taken = tuple(card_list(view["picked"]) if "picked" in view else [] if taken is None else [taken])
        self.rummy_by, self.out, self.champion = (number(view[k], n, True) for k in ("rummy", "out", "champion"))
        self.totals = [int(t) for t in view["totals"]]
        if "rounds" in view:
            self.rounds = [[tuple(map(int, score)) for score in r] for r in view["rounds"]]
        if len(self.totals) != n or any(len(r) != n or any(len(score) != 3 for score in r) for r in self.rounds):
            raise ValueError("bad scores")
        self.floating = view["floating"] is True
        self.duel = self.read_duel(view["duel"], n) if view["duel"] else None
        return was

    @staticmethod
    def read_duel(data, n):
        duel = R.SuddenDeath.__new__(R.SuddenDeath)
        duel.players = [number(p, n) for p in data["players"]]
        duel.picks = {number(p, n): number(i, 3) for p, i in data["picks"]}
        duel.cards = {p: [None] * 3 for p in duel.players}
        for p, card in data["cards"]:
            duel.cards[p][duel.picks[p]] = number(card, 52)
        if not duel.players or not set(duel.picks) <= set(duel.players) or duel.done and any(
                duel.cards[p][i] is None for p, i in duel.picks.items()):
            raise ValueError("bad sudden death")
        return duel
