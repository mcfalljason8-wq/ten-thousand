"""Spades over the internet. SpadesMatch is the game as the server keeps it: it deals, checks every move and
plays for the computers, and view() is all that one player may know. Seen is that view on a player's own
device, where cards nobody showed them are only numbers from 54 up. Whoever may still bid blind is not told
their own cards before they ask for them."""
from dataclasses import dataclass

from . import spades as S
from . import spades_ai as ai

CARDS = S.BIG + 1
# Seconds to watch each move before a computer makes the next one. bids: the last bid of a hand.
PACE = {"deal": 2.9, "look": 0, "bid": .9, "bids": 1.4, "play": .8, "trick": 1.7}


@dataclass
class SpadesRules:
    target: int = 500
    level: str = "easy"
    jokers: bool = False


def read_rules(data):
    level = data.get("level")
    return SpadesRules(max(50, min(10_000, int(data.get("target", 500)))), level if level in list(ai.LEVELS) else "easy",
                       data.get("jokers") is True)


class SpadesMatch:
    def __init__(self, names, rules, clock, rng=None):
        self.game = S.Spades(names, rules.target, rules.jokers, rng)
        self.rng, self.level, self.clock = self.game.rng, ai.LEVELS[rules.level], clock
        self.step = 0
        self.dealt()

    def dealt(self):
        self.ready = self.clock() + PACE["deal"]

    @property
    def over(self):
        return self.game.winner is not None

    @property
    def seat(self):
        return None if self.game.phase == S.OVER else self.game.current

    # -- moves: each returns what everyone may know about it, or None if it is not allowed --
    def move(self, seat, do, msg, owner=False, computers=()):
        event, game = None, self.game
        if do in ("look", "bid", "play"):
            if seat == self.seat:
                event = getattr(self, do)(msg)
        elif do == "next" and owner:
            event = self.next()
        if event is None:
            return None
        self.step += 1
        pace = ("bids" if do == "bid" and game.phase == S.PLAY else "trick" if do == "play" and event["taker"] >= 0 else do)
        if pace in PACE:
            self.ready = self.clock() + PACE[pace]
        return {"do": do, "who": seat, **event}

    def look(self, msg):
        return {} if self.game.look(self.game.current) else None

    def bid(self, msg):
        n, blind = msg.get("n"), msg.get("blind") is True
        return {"n": n, "blind": blind} if self.game.bid(n, blind) else None

    def play(self, msg):
        card = msg.get("card")
        taker = self.game.play(card) if type(card) is int else None
        return None if taker is None else {"card": card, "taker": taker}

    def next(self):
        if self.game.phase != S.OVER or self.over:
            return None
        self.game.deal()
        self.dealt()
        return {}

    # -- the computers --
    def tick(self, computers):
        """One thing that happens by itself now, or None."""
        game = self.game
        if game.phase == S.OVER or self.clock() < self.ready or game.current not in computers:
            return None
        who = game.current
        if game.phase == S.PLAY:
            return self.move(who, "play", {"card": ai.choose(game, self.rng, self.level)})
        if game.may_blind(who):
            if ai.blind(game, self.level, self.rng):
                return self.move(who, "bid", {"n": 0, "blind": True})
            game.look(who)
        return self.move(who, "bid", {"n": ai.choose_bid(game, self.rng, self.level)})

    # -- what one player may know --
    def view(self, seat, everything=False):
        game = self.game
        seen = {"hands": [h if k == seat and game.looked[k] else len(h) for k, h in enumerate(game.hands)],
                "dealer": game.dealer, "now": game.current, "phase": game.phase, "bids": game.bids, "blind": game.blind,
                "looked": game.looked, "won": game.won, "broken": game.broken, "trick": game.trick, "tricks": game.tricks,
                "totals": game.totals, "bags": game.bags, "winner": game.winner}
        if everything or game.phase == S.OVER:
            seen["rounds"] = game.rounds
        return seen


def number(value, below, none=False, least=0):
    if none and value is None:
        return None
    if type(value) is not int or not least <= value < below:
        raise ValueError("bad number")
    return value


def read_trick(value):
    trick = [(number(p, S.PLAYERS), number(card, CARDS)) for p, card in value]
    if [p for p, _ in trick] != [(trick[0][0] + k) % S.PLAYERS for k in range(len(trick))] if trick else False:
        raise ValueError("bad trick")
    return trick


def read_round(value):
    """What a hand brought one side."""
    found = {k: int(value[k]) for k in ("bid", "won", "points", "bags", "fine", "score")}
    return {**found, "nils": [(number(p, S.PLAYERS), int(points)) for p, points in value["nils"]]}


class Seen(S.Spades):
    """The game as one player sees it. me None: they only watch."""
    def __init__(self, names, rules, me):
        if len(names) != S.PLAYERS:
            raise ValueError("bad table")
        self.names, self.target, self.jokers, self.me = list(names), rules.target, rules.jokers, me
        self.rng, self.tokens = None, CARDS
        self.hands, self.rounds = [[] for _ in names], []

    def token(self):
        self.tokens += 1
        return self.tokens - 1

    def take_in(self, view, event=None, fresh=False):
        """Bring this up to date after an event. Returns {card: the number it had until now} for those
        that were turned over. fresh: a new hand, or coming in later."""
        four, was = range(S.PLAYERS), {}
        hands = [number(h, S.TRICKS + 1) if type(h) is int else [number(c, CARDS) for c in h] for h in view["hands"]]
        looked, blind = ([v is True for v in view[k]] for k in ("looked", "blind"))
        bids = [number(n, S.TRICKS + 1, True) for n in view["bids"]]
        won = [number(n, S.TRICKS + 1) for n in view["won"]]
        if not len(hands) == len(looked) == len(blind) == len(bids) == len(won) == S.PLAYERS:
            raise ValueError("bad table")
        if any(type(h) is list and (k != self.me or not looked[k] or len(h) > S.TRICKS or len(set(h)) != len(h)) for k, h in enumerate(hands)):
            raise ValueError("bad hand")
        if self.me is not None and looked[self.me] and type(hands[self.me]) is int:
            raise ValueError("no hand")
        if fresh:
            self.hands = [[] for _ in four]
        elif event and event.get("do") == "play":
            held, card = self.hands[number(event["who"], S.PLAYERS)], number(event["card"], CARDS)
            if card in held:
                held.remove(card)
            elif held:
                was[card] = held.pop(len(held) // 2)
        for k, h in enumerate(hands):
            held = self.hands[k]
            if type(h) is list:
                hidden = [c for c in held if c >= CARDS]
                for c in h:
                    if c not in held and hidden:
                        was[c] = hidden.pop(0)
                self.hands[k] = h
            else:
                del held[h:]
                held += [self.token() for _ in range(h - len(held))]
        self.looked, self.blind, self.bids, self.won = looked, blind, bids, won
        self.trick, self.tricks = read_trick(view["trick"]), [read_trick(t) for t in view["tricks"]]
        self.dealer, self.current = number(view["dealer"], S.PLAYERS), number(view["now"], S.PLAYERS)
        self.phase, self.broken = view["phase"], view["broken"] is True
        self.winner = number(view["winner"], 2, True)
        if (self.phase not in (S.BID, S.PLAY, S.OVER) or (None in bids) != (self.phase == S.BID) or len(self.trick) >= S.PLAYERS
                or len(self.tricks) > S.TRICKS or any(len(t) != S.PLAYERS for t in self.tricks)):
            raise ValueError("bad phase")
        self.totals, self.bags = [int(v) for v in view["totals"]], [number(v, S.BAGS) for v in view["bags"]]
        if "rounds" in view:
            self.rounds = [[read_round(side) for side in hand] for hand in view["rounds"]]
        if (not len(self.totals) == len(self.bags) == 2 or any(len(hand) != 2 for hand in self.rounds)
                or self.phase == S.OVER and not self.rounds):
            raise ValueError("bad scores")
        return was
