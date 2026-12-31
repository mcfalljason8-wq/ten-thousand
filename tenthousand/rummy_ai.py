"""How the computer plays Rummy. It looks only at what a person in its seat could see:
its own hand, the table, the path, how many cards everyone holds and what they picked up."""
import random
from dataclasses import dataclass
from math import prod

from .rummy import Run, new_run, plays_with, rank, suit, value


@dataclass(frozen=True)
class Level:
    name: str
    slip: float                 # how often it overlooks a card that could be played
    notice: float               # how often it notices a rummy on the board
    calls: tuple                # and after how many seconds
    memory: int = 0             # how many of the cards someone picked up it remembers
    guard: float = 0            # how much it cares what a discard gives to the others


EASY = Level("Easy", .07, .8, (2.5, 7))
MEDIUM = Level("Medium", .04, .85, (2.3, 6.2), 3, .1)
HARD = Level("Hard", 0, .93, (2, 5.5), 10, 1)
LEVELS = {"easy": EASY, "medium": MEDIUM, "hard": HARD}


def worth(game, cards, target):
    run = new_run(cards) if target is None else game.runs[target]
    if target is not None:
        run = type(run)(run.kind, run.with_cards(cards))
    return sum(run.points(c) for c in cards)


def plays(game, hand, must=None):
    """Every way to lay something down from this hand, the best first."""
    found = {(tuple(sorted(cards)), target) for card in ([must] if must is not None else hand)
             for cards, target in plays_with(card, hand, game.runs)}
    return sorted(found, key=lambda p: (-worth(game, *p), -len(p[0]), str(p)))


def layout(game, hand, must=None):
    """(points laid, cards left) after laying down what it can, one play after the other."""
    points, hand = 0, list(hand)
    while True:
        # Off the table's runs only as they are now; close enough to compare choices.
        found = plays(game, hand, must)
        if not found:
            return points, hand
        cards, target = found[0]
        points, must = points + worth(game, cards, target), None
        hand = [c for c in hand if c not in cards]


def hope(card, hand):
    """How well a card goes with others that are not laid down yet."""
    others = [c for c in hand if c != card]
    pairs = sum(rank(c) == rank(card) for c in others)
    near = sum(suit(c) == suit(card) and min(abs(rank(c) - rank(card)), 13 - abs(rank(c) - rank(card))) <= 2 for c in others)
    return 4 * pairs + 3 * near


def judge(points, left, danger):
    return points - danger * sum(map(value, left)) + .6 * sum(min(6, hope(c, left)) for c in left)


def choose_draw(game, level=EASY):
    """None for the deck, or the place in the path to pick up from."""
    if game.floating or game.deck and game.quiet >= 2 * len(game.names):
        return None                     # or they could go on swapping the top card forever
    return easy_draw(game) if level is EASY else Mind(game, level).draw()


def easy_draw(game):
    hand = game.hand
    danger = .9 if min(len(h) for k, h in enumerate(game.hands) if k != game.current) <= 2 else .45
    best, choice = judge(*layout(game, hand), danger) + 3 * bool(game.deck), None     # a new card is worth a little
    for i in range(len(game.path)):
        if game.can_take(i):
            top = i == len(game.path) - 1
            points, left = layout(game, hand + game.path[i:], None if top else game.path[i])
            if left and set(left) <= set(game.locked(game.path[i:])):
                continue                # it could not be discarded
            score = judge(points, left, danger)
            if score > best:
                best, choice = score, i
    return choice


def choose_play(game, rng=random, level=EASY):
    """(cards, target) to lay down next, or None to go on to the discard."""
    found = [(cards, target) for cards, target in plays(game, game.hand, game.must) if target in game.targets(cards)]
    if not found:
        return None
    best = found[0] if level is EASY or len(found) == 1 else Mind(game, level).play(found)
    if game.must is None and not game.floating:
        if len(game.hand) == 1 and game.can_discard(game.hand[0]):
            return None                 # going out beats floating
        if len(best[0]) == 1 and best[1] is not None and any(map(game.can_discard, game.hand)) and rng.random() < level.slip:
            return None
    return best


def choose_discard(game, level=EASY):
    hand = [c for c in game.hand if game.can_discard(c)]
    if level is not EASY and len(hand) > 1:
        return Mind(game, level).discard(hand)
    return min(hand, key=lambda c: (bool(game.fits(c)) and len(hand) > 1 and 30) + hope(c, game.hand) * 1.5 - value(c) * .6)


class Mind:
    """The better players. They weigh every card they could keep: how likely it is still to be
    played, against being caught with it; and before a discard, who could use it."""
    def __init__(self, game, level):
        self.game, self.level, self.me = game, level, game.current
        self.others = [k for k in range(len(game.names)) if k != game.current]
        # Cards I remember others picking up. All others I have not seen are in the deck or in some hand.
        self.held = {k: set(game.shown[k][-level.memory:]) for k in self.others}
        known = {*game.hand, *game.path, *(c for run in game.runs for c in run.cards)}.union(*self.held.values())
        self.unseen = [c for c in range(52) if c not in known]
        least = min(len(game.hands[k]) for k in self.others)
        n = len(game.names)
        self.turns = max(1, min(len(game.deck) / n, 1 + .8 * least))        # how many I may still get
        self.caught = max(.35, min(1, 1.25 / self.turns))                   # the danger in holding on to cards
        self.come = min(.5, (1 + .5 * (n - 1)) * self.turns / max(1, len(self.unseen)))
        self.anyone = min(.7, n * self.turns / max(1, len(self.unseen)))    # that a card turns up in any hand
        self.runs = game.runs                                               # as they are in the plan being weighed

    # -- what a hand is worth --
    def prospects(self, hand, path):
        """({card: what keeping it is worth}, what a card from the deck may bring)."""
        miss, luck = dict.fromkeys(hand, 1.0), 0
        chances = [(x, self.come) for x in self.unseen] + [(x, .55) for x in path]
        chances += [(x, .1) for cards in self.held.values() for x in cards]
        for i, (x, chance) in enumerate(chances):
            found = plays_with(x, hand, self.runs)
            if not found:
                continue
            mates = {c for cards, _ in found for c in cards if c != x}
            for c in mates:
                miss[c] *= 1 - chance
            for c in self.opened(x, found, hand) - mates:   # it does not matter who plays x
                miss[c] *= 1 - (self.anyone if chance == self.come else chance)
            if i < len(self.unseen):
                luck += max(sum(map(value, cards)) for cards, _ in found) / len(self.unseen)
        return {c: value(c) * (1 - m - m * self.caught) + .12 * min(6, hope(c, hand)) for c, m in miss.items()}, luck

    def opened(self, x, found, hand):
        """The cards that play once x lies on the table: the ace, when x is the king on 10 J Q."""
        cards = set()
        for run in {t for played, t in found if played == (x,) and t is not None}:
            row = self.runs[run]
            if row.kind == "series":
                row = Run(row.kind, row.with_cards([x]))
                while more := [c for c in hand if c not in cards and suit(c) == suit(x) and row.with_cards([c])]:
                    cards.add(more[0])
                    row = Run(row.kind, row.with_cards(more[:1]))
        return cards

    def lay_out(self, hand, must=None, first=None):
        """(points laid, cards left), laying down everything it can; self.runs then is the table after that."""
        points, hand = 0, list(hand)
        self.runs = list(self.game.runs)
        while found := [first] if first else plays(self, hand, must):
            cards, target = found[0]
            points, must, first = points + worth(self, cards, target), None, None
            hand = [c for c in hand if c not in cards]
            if target is None:
                self.runs.append(new_run(cards))
            else:
                run = self.runs[target]
                self.runs[target] = Run(run.kind, run.with_cards(cards))
        return points, hand

    def rate(self, hand, path, must=None, first=None, taken=()):
        """What it comes to, one card being discarded in the end, but not a top card just picked up."""
        points, left = self.lay_out(hand, must, first)
        if left and set(left) <= set(taken):
            return points - 40                  # one run too many: nothing could be discarded
        if len(left) == 1:                      # going out leaves the others with what they hold
            return points + 4 + 3 * sum(len(self.game.hands[k]) for k in self.others) / len(self.others)
        keep, _ = self.prospects(left, path)
        return points + sum(keep.values()) - min((v for c, v in keep.items() if c not in taken), default=0)

    # -- the choices --
    def draw(self):
        game, hand = self.game, self.game.hand
        points, left = self.lay_out(hand)
        keep, luck = self.prospects(left, game.path)
        best, choice = points + sum(keep.values()) - .5 * min(0, min(keep.values(), default=0)) + luck, None
        for i in range(len(game.path)):
            if game.can_take(i):
                top = game.deck and i == len(game.path) - 1
                score = self.rate(hand + game.path[i:], game.path[:i], None if top else game.path[i],
                                  taken=game.locked(game.path[i:]))
                if score > best:
                    best, choice = score, i
        return choice

    def play(self, found):
        return max(found[:12], key=lambda p: self.rate(self.game.hand, self.game.path, self.game.must, p, self.game.taken))

    def discard(self, hand):
        self.runs = self.game.runs
        keep, _ = self.prospects(self.game.hand, self.game.path)
        return min(hand, key=lambda c: keep[c] + self.gift(c) * self.level.guard + 30 * bool(self.game.fits(c)))

    def gift(self, card):
        """What the others may gain once this card lies on the path."""
        game, total = self.game, 0
        for k in self.others:
            hand = game.hands[k]
            if not hand:                        # floating: draws from the deck
                continue
            hidden = max(0, len(hand) - len(self.held[k])) / max(1, len(self.unseen))
            odds = {**dict.fromkeys(self.unseen, hidden), **dict.fromkeys(self.held[k], 1), **dict.fromkeys(game.path, 1)}
            near = [c for c in odds if rank(c) == rank(card) or suit(c) == suit(card)]
            ways = [(prod(odds[c] for c in cards if c != card), sum(map(value, cards)))
                    for cards, target in plays_with(card, near, game.runs) if target is not None or len(cards) == 3]
            if ways:
                miss = prod(1 - chance for chance, _ in ways)
                total += (1 - miss) * max(ways)[1]
        return total / len(self.others) ** .5
