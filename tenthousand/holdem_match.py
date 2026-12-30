"""Texas Hold 'Em over the internet. HoldemMatch is the game as the server keeps it: it deals, checks every move
and plays for the computers, and view() is all that one player, or someone who only watches, may know. Seen is
that view on a player's own device, where cards nobody showed them are only numbers from 52 up.

There are two kinds of tables. Casual: equal chips, and the last one who has any wins. Pro: everyone buys in
with chips from their purse (purses.py), sees blinds, an ante and a limit as the table was made, and may get up
at any time with what they have in front of them."""
from dataclasses import dataclass

from . import holdem as H
from . import holdem_ai as ai

# Seconds to watch each move before the next one.
PACE = {"deal": .2, "think": (.9, 1.5), "round": 1.0, "cards": 2.1, "show": 2.9, "over": 5.0, "showdown": 8.0}
BUYS = (100, 200, 300, 500, 750, 1000, 1500, 2000, 3000, 5000, 7500, 10_000, 15_000, 20_000, 50_000, 100_000)
STAKES = (0, 1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000)        # for blinds and antes
DOS = (H.FOLD, H.CHECK, H.CALL, H.RAISE)


@dataclass
class HoldemRules:
    pro: bool = False
    chips: int = 1000               # to start with; in pro, the buy-in
    rise: int = 10                  # casual only, and so are these
    ante: bool = False
    level: str = "easy"
    small: int = 10                 # pro only, and so are these
    big: int = 20
    stake: int = 0                  # the ante, in chips
    limit: bool = False             # pot limit


def whole(value, low, high, default):
    return max(low, min(high, value)) if type(value) is int else default


def read_rules(data):
    pro, level = data.get("pro") is True, data.get("level")
    level = level if level in list(ai.LEVELS) else "easy"
    chips, rise = data.get("chips"), data.get("rise")
    if not pro:
        return HoldemRules(False, chips if chips in H.CHIPS else 1000, rise if type(rise) is int and rise in H.RISES else 10,
                           data.get("ante") is True, level)
    chips = whole(chips, 20, 1_000_000, 1000)
    big = whole(data.get("big"), 2, chips // 5, max(2, min(20, chips // 5)))
    return HoldemRules(True, chips, 0, False, level, whole(data.get("small"), 1, big, max(1, big // 2)), big,
                       whole(data.get("stake"), 0, big, 0), data.get("limit") is True)


def about(rules):
    """The table in a few words."""
    if not rules.pro:
        return f"{rules.chips:,} chips each, {rules.level} computers"
    ante = f", ante {rules.stake:,}" if rules.stake else ""
    return f"Pro, buy-in {rules.chips:,}, blinds {rules.small:,}/{rules.big:,}{ante}, {'pot' if rules.limit else 'no'} limit"


def table_for(names, rules, rng=None):
    if rules.pro:
        return H.Holdem(names, rules.chips, 0, rules.stake, rng, (rules.small, rules.big), rules.limit)
    return H.Holdem(names, rules.chips, rules.rise, rules.ante, rng)


class HoldemMatch:
    def __init__(self, names, rules, clock, rng=None):
        self.game, self.rules, self.clock = table_for(names, rules, rng), rules, clock
        self.rng, self.step = self.game.rng, 0
        # In pro nobody knows whom they are up against.
        self.levels = [ai.LEVELS[self.rng.choice(list(ai.LEVELS)) if rules.pro else rules.level] for _ in names]
        self.dealt()

    def dealt(self):
        self.ready = self.clock() + PACE["deal"] * len(self.game.dealt) + 1.2

    @property
    def over(self):
        return bool(self.game.winners)

    @property
    def seat(self):
        return self.game.current

    # -- each of these returns what everyone may know about it, or None if it is not allowed --
    def act(self, seat, do, to=0):
        game = self.game
        if do not in DOS or seat is None or seat != game.current:
            return None
        opened = game.high > 0
        chips = game.act(do, to if type(to) is int else 0)
        if chips is None:
            return None
        self.wait()
        return self.did(do, seat, chips=chips, to=to if do == H.RAISE else 0, opened=opened)

    def did(self, do, who=None, **more):
        self.step += 1
        return {"do": do, "who": who, **more}

    people = None                   # seats of the people who are here, as far as it matters who they are

    def wait(self):
        """Time to watch a move. The computers hurry once no person is left in the hand."""
        pace = PACE["round"] if self.game.current is None else self.rng.uniform(*PACE["think"])
        brisk = self.people is not None and not set(self.people) & set(self.game.live)
        self.ready = self.clock() + pace * (.45 if brisk else 1)

    def next(self):
        """Do not wait any longer for the next hand."""
        if self.game.phase == H.OVER and not self.over:
            self.ready = self.clock()

    def quit(self, seat):
        """Someone gets up. Returns (what happened, the chips they take along)."""
        was = self.game.current
        chips = self.game.quit(seat)
        if self.game.current != was:
            self.wait()
        return self.did("quit", seat), chips

    def buy(self, seat):
        return self.did("buy", seat) if self.game.buy(seat) else None

    def tick(self, computers, asleep=()):
        """One thing that happens by itself now, or None. asleep: they check, or fold, when it is their turn."""
        game = self.game
        if self.over or self.clock() < self.ready:
            return None
        if game.phase == H.OVER:
            game.deal()
            self.dealt()
            return self.did("deal")
        if game.current is None:
            phase = game.go_on()
            self.ready = self.clock() + PACE["showdown" if game.values else "over" if phase == H.OVER else "show" if game.showing else "cards"]
            return self.did("go")
        seat = game.current
        if seat in asleep:
            return self.act(seat, H.FOLD if game.to_call else H.CHECK)
        if seat in computers:
            return self.act(seat, *ai.choose(game, self.rng, self.levels[seat]))
        return None

    # -- what one player may know --
    def view(self, seat=None, everything=True):
        """seat None: someone who only watches. There is never more to tell than this."""
        g = self.game
        open_ = {p for p in g.live if g.showing and (g.phase != H.OVER or p in g.values)}
        return {"hands": [h if p == seat or p in open_ else len(h) for p, h in enumerate(g.hands)],
                "no": g.hand_no, "button": g.button, "sb": g.sb, "bb": g.bb, "small": g.small, "big": g.big, "ante": g.ante_now,
                "dealt": g.dealt, "folded": sorted(g.folded), "board": g.board, "burnt": len(g.burnt), "stacks": g.stacks,
                "bets": g.bets, "put": g.put, "met": [[p, high] for p, high in g.met.items()], "raises": g.raises,
                "high": g.high, "step": g.step, "phase": g.phase, "now": g.current, "back": g.back, "won": g.won,
                "results": g.results, "gone": [[p, *how] for p, how in g.gone.items()], "began": g.began}


def number(value, low, high, none=False):
    if none and value is None:
        return None
    if type(value) is not int or not low <= value < high:
        raise ValueError("bad number")
    return value


class Seen(H.Holdem):
    """The game as one player sees it. me: None for someone who only watches."""
    MOST = 10 ** 12

    def __init__(self, names, rules, me):
        self.names, self.me, self.rng = list(names), me, None
        self.chips, self.rise, self.ante, self.limit = rules.chips, rules.rise, rules.ante, rules.limit
        self.hands, self.hand_no = [[] for _ in names], 0

    @staticmethod
    def hidden(p, i):
        """What stands for a card we cannot see: always the same for the same place."""
        return 52 + 2 * p + i

    def take_in(self, view):
        """Bring this up to date. Returns {card: what stood for it until now} for cards that were turned over."""
        n = len(self.names)

        def chips(values):
            if len(values) != n:
                raise ValueError("bad table")
            return [number(v, 0, self.MOST) for v in values]

        def seats(values):
            return [number(p, 0, n) for p in values]
        if len(view["hands"]) != n or view["phase"] not in (H.PRE, H.FLOP, H.TURN, H.RIVER, H.OVER):
            raise ValueError("bad table")
        hands, seen = [], [number(c, 0, 52) for c in view["board"]]
        for p, h in enumerate(view["hands"]):
            if type(h) is int:
                hands.append([self.hidden(p, i) for i in range(number(h, 0, 3))])
            else:
                hands.append([number(c, 0, 52) for c in h])
                seen += h
                if len(h) not in (0, 2):
                    raise ValueError("bad hand")
        if len(set(seen)) != len(seen) or len(view["board"]) > 5:
            raise ValueError("bad cards")
        was = {}
        if view["no"] == self.hand_no:
            was = {c: old for h, o in zip(hands, self.hands) for c, old in zip(h, o) if c != old}
        self.hands, self.board = hands, list(view["board"])
        self.deck, self.burnt = [70, 71, 72], [80 + i for i in range(number(view["burnt"], 0, 4))]
        self.hand_no = number(view["no"], 1, self.MOST)
        self.button, self.sb, self.bb = seats([view["button"], view["sb"], view["bb"]])
        self.small, self.big, self.ante_now, self.high, self.step = (
            number(view[k], 0, self.MOST) for k in ("small", "big", "ante", "high", "step"))
        self.dealt, self.folded = seats(view["dealt"]), set(seats(view["folded"]))
        self.stacks, self.bets, self.put, self.raises, self.won, self.began = (
            chips(view[k]) for k in ("stacks", "bets", "put", "raises", "won", "began"))
        self.met = {number(p, 0, n): number(high, 0, self.MOST) for p, high in view["met"]}
        self.phase, self.current = view["phase"], number(view["now"], 0, n, True)
        self.back = view["back"] and (number(view["back"][0], 0, n), number(view["back"][1], 0, self.MOST))
        self.results = [(number(pot, 0, self.MOST), seats(who)) for pot, who in view["results"]]
        self.gone = {number(p, 0, n): (number(no, 0, self.MOST), number(had, 0, self.MOST)) for p, no, had in view["gone"]}
        self.last_raiser, self.values = None, {}
        if self.phase == H.OVER and len(self.live) > 1:
            if len(self.board) != 5 or any(c > 51 for p in self.live for c in self.hands[p]):
                raise ValueError("bad showdown")
            self.values = {p: H.strength(self.hands[p] + self.board) for p in self.live}
        return was
