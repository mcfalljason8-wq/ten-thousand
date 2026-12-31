"""Rummy: cards, runs, turns and scores. No graphics in here.

A card is a number from 0 to 51: its suit is card // 13 and its rank card % 13 + 1.
What is laid down belongs to whoever laid it, but everyone may play off of it.
"""
import random
from dataclasses import dataclass, field
from itertools import combinations

SUITS = ("spades", "hearts", "clubs", "diamonds")
RANKS = ("", "A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")
HAND = 7
MOST = 6                        # players
DRAW, PLAY, OVER = "draw", "play", "over"


def suit(card):
    return card // 13


def rank(card):
    return card % 13 + 1


def value(card):
    """What it costs to be left with it."""
    r = rank(card)
    return 15 if r == 1 else 10 if r >= 10 else 5


def in_a_row(ranks):
    """The places these ranks take in a series, lowest first, or None. An ace is 1 or 14, never both ways."""
    for ace in (14, 1):
        places = sorted(ace if r == 1 else r for r in ranks)
        if all(b - a == 1 for a, b in zip(places, places[1:])):
            return places
        if 1 not in ranks:
            break
    return None


@dataclass
class Run:
    """Cards laid down together, and by whom."""
    kind: str                                   # "set" (of a kind) or "series"
    cards: list                                 # a series lowest first
    owner: dict = field(default_factory=dict)   # card -> player

    @property
    def dead(self):
        """All four of a kind are down: nothing can be added."""
        return self.kind == "set" and len(self.cards) == 4

    def points(self, card):
        low = self.kind == "series" and rank(card) == 1 and self.cards[0] == card
        return 5 if low else value(card)

    def with_cards(self, cards):
        """This run's cards after adding some, or None if they do not fit."""
        everything = [*self.cards, *cards]
        if self.kind == "set":
            return everything if len(everything) <= 4 and len({rank(c) for c in everything}) == 1 else None
        return series(everything)


def series(cards):
    """The cards in order if they follow each other in one suit."""
    if len({suit(c) for c in cards}) != 1:
        return None
    places = in_a_row([rank(c) for c in cards])
    return places and sorted(cards, key=lambda c: places[-1] if rank(c) == 1 and places[-1] == 14 else rank(c))


def new_run(cards):
    """The run these cards make by themselves, or None."""
    if len(cards) < 3:
        return None
    if len(cards) <= 4 and len({rank(c) for c in cards}) == 1:
        return Run("set", list(cards))
    row = series(cards)
    return Run("series", row) if row else None


def plays_with(card, pool, runs):
    """Every way to lay down this card, with others from pool if need be: [(cards, target)].
    target is the number of a run to play off of, or None for a run of its own."""
    found = []
    same = [c for c in pool if rank(c) == rank(card) and c != card]
    for n in (2, 3):
        found += [((card, *more), None) for more in combinations(same, n)]
    mine = {rank(c): c for c in pool if suit(c) == suit(card)}
    mine[rank(card)] = card
    if 1 in mine:
        mine[14] = mine[1]
    for at in {1: (1, 14)}.get(rank(card), (rank(card),)):
        low, high = at, at
        while low - 1 in mine:
            low -= 1
        while high + 1 in mine:
            high += 1
        for a in range(low, at + 1):
            for b in range(max(at, a + 2), high + 1):
                if b - a < 13:                  # never the same ace at both ends
                    found.append((tuple(mine[k] for k in range(a, b + 1)), None))
        for i, run in enumerate(runs):
            if run.kind != "series" or suit(run.cards[0]) != suit(card):
                continue
            places = in_a_row([rank(c) for c in run.cards])
            reach = range(at, places[0]) if at < places[0] else range(places[-1] + 1, at + 1)
            if all(k in mine for k in reach):
                cards = tuple(mine[k] for k in reach)
                if run.with_cards(cards):
                    found.append((cards, i))
    found += [((card,), i) for i, run in enumerate(runs) if run.kind == "set" and run.with_cards([card])]
    return found


class Rummy:
    """One game: rounds are dealt until someone reaches the target."""
    def __init__(self, names, target=500, rng=None, sudden=False):
        self.names, self.target = list(names), target
        self.sudden = sudden                    # house rule: a tie at the end is settled by sudden death
        self.champion = None                    # who won that
        self.rng = rng or random.SystemRandom()
        self.totals = [0] * len(self.names)
        self.rounds = []                        # per round: per player (pot, hand, score)
        self.dealer = -1                        # whoever makes the game deals first
        self.deal()

    # -- a round --
    def deal(self):
        self.dealer = (self.dealer + 1) % len(self.names)
        self.deck = list(range(52))
        self.rng.shuffle(self.deck)
        self.hands = [[] for _ in self.names]
        for _ in range(HAND):
            for k in range(len(self.names)):
                self.hands[(self.dealer + 1 + k) % len(self.names)].append(self.deck.pop())
        self.path = [self.deck.pop()]           # the discards, oldest first
        self.runs = []
        self.shown = [[] for _ in self.names]   # what everyone saw go into each hand, oldest first
        self.quiet = 0                          # turns since someone drew from the deck or laid something down
        self.rummy_by = None                    # who discarded a card that could have been played
        self.current = self.dealer
        self.out = None                         # who ended the round
        self.next_turn()

    def next_turn(self):
        self.current = (self.current + 1) % len(self.names)
        self.settle()

    def settle(self):
        """Begin the turn of the current player. Once the deck is used up, whoever cannot play
        anything is passed over, and when nobody can, the round ends."""
        for _ in self.names:
            self.phase = DRAW
            self.floating = not self.hand       # plays without cards: draws one from the deck
            self.must = None                    # the card a run has to be made with
            self.taken = ()                     # the top card, if it was picked up by itself: to be kept or played, not discarded
            if self.deck or self.can_play():
                return
            self.current = (self.current + 1) % len(self.names)
        self.finish(None)

    @property
    def hand(self):
        return self.hands[self.current]

    # -- drawing --
    def can_play(self):
        """Whether the current player could lay something down without the deck."""
        return (any(plays_with(c, self.hand, self.runs) for c in self.hand)
                or any(self.can_take(i) for i in range(len(self.path))))

    def draw(self):
        """The top card of the deck. Once there is none, one plays on with what one has: None."""
        if self.phase != DRAW:
            return None
        self.phase = PLAY
        if not self.deck:
            return None
        self.hand.append(self.deck.pop())
        self.quiet = 0
        return self.hand[-1]

    def can_take(self, i):
        """Whether the path may be picked up from its i-th card on. The top card is free to take
        while there is a deck; any other has to be played."""
        if self.phase != DRAW or self.floating or not 0 <= i < len(self.path):
            return False
        if self.deck and i == len(self.path) - 1:
            return True
        hand, picked = self.hand + self.path[i:], self.locked(self.path[i:])
        return any(self.goes_on(cards, target, hand, picked) for cards, target in plays_with(self.path[i], hand, self.runs))

    @staticmethod
    def locked(cards):
        """Which of the cards picked up may not be discarded in the same turn: a top card taken by itself. After
        digging deeper only the first one has to be played, and any of the others may go."""
        return tuple(cards) if len(cards) == 1 else ()

    def take(self, i):
        if not self.can_take(i):
            return []
        cards = self.path[i:]
        del self.path[i:]
        self.rummy_by = None
        self.hand.extend(cards)
        self.shown[self.current].extend(cards)
        self.must = cards[0] if len(cards) > 1 or not self.deck else None
        self.taken = self.locked(cards)
        self.phase = PLAY
        return cards

    # -- laying down --
    def targets(self, cards):
        """Where these cards could go together: numbers of runs, and None for a new run."""
        return [target for target in self.fitting(cards) if self.goes_on(cards, target, self.hand, self.taken)]

    def strands(self, cards):
        """They would go somewhere, but leave only the card just picked up, which may not be discarded."""
        return bool(self.fitting(cards)) and not self.targets(cards)

    def goes_on(self, cards, target, hand, picked, runs=None):
        """Whether the turn can still end once these are laid down: with a card to discard that was not
        picked up in it, or with nothing left at all."""
        hand, runs = [c for c in hand if c not in cards], list(self.runs if runs is None else runs)
        if not hand or not set(hand) <= set(picked):
            return True
        if target is None:
            runs.append(new_run(cards))
        else:
            runs[target] = Run(runs[target].kind, runs[target].with_cards(cards))
        return any(self.goes_on(more, to, hand, picked, runs) for c in hand for more, to in plays_with(c, hand, runs))

    def fitting(self, cards):
        if self.phase != PLAY or not cards or not set(cards) <= set(self.hand) or len(set(cards)) != len(cards):
            return []
        if self.must is not None and self.must not in cards:
            return []
        found = [i for i, run in enumerate(self.runs) if run.with_cards(cards)]
        return found + [None] if new_run(cards) else found

    def lay(self, cards, target=None):
        if target not in self.targets(cards):
            return False
        for c in cards:
            self.leaves(c)
        self.quiet = 0
        self.put(cards, target, self.current)
        self.must = None
        if not self.hand:                       # everything is down and there is no discard: floating
            self.next_turn()
        return True

    def leaves(self, card):
        self.hand.remove(card)
        if card in self.shown[self.current]:
            self.shown[self.current].remove(card)

    def put(self, cards, target, player):
        if target is None:
            self.runs.append(new_run(cards))
            target = -1
        else:
            self.runs[target].cards = self.runs[target].with_cards(cards)
        self.runs[target].owner.update(dict.fromkeys(cards, player))

    def finished(self, run):
        """Nothing can be added to this run any more, whatever anyone holds: it is complete, or
        every card that would go next is on the table already."""
        s = suit(run.cards[0])
        if run.kind == "set":
            wanted = {13 * k + rank(run.cards[0]) - 1 for k in range(4)}
        else:
            places = in_a_row([rank(c) for c in run.cards])
            wanted = {13 * s + (k - 1) % 13 for k in (places[0] - 1, places[-1] + 1) if 1 <= k <= 14}
        return wanted <= {c for other in self.runs for c in other.cards}

    # -- discarding --
    def fits(self, card):
        """The runs on the table this card could be played off of."""
        return [i for i, run in enumerate(self.runs) if run.with_cards([card])]

    def can_discard(self, card):
        if self.phase != PLAY or card not in self.hand or self.must is not None or card in self.taken:
            return False
        return not (self.floating and self.fits(card))      # a floating player has to play it if it plays

    def discard(self, card):
        if not self.can_discard(card):
            return False
        self.leaves(card)
        self.path.append(card)
        self.quiet += 1
        self.rummy_by = self.current if self.fits(card) else None
        if self.hand:
            self.next_turn()
        else:
            self.finish(self.current)
        return True

    # -- a rummy on the board --
    def can_call(self, player):
        """Whether the top of the path is a rummy that this player may claim."""
        return (self.phase != OVER and self.rummy_by is not None and self.rummy_by != player
                and bool(self.path) and bool(self.fits(self.path[-1])))

    def call(self, player):
        """Returns the card, now in that player's pot, or None."""
        if not self.can_call(player):
            return None
        card = self.path.pop()
        self.put([card], self.fits(card)[0], player)
        self.rummy_by = None
        if self.phase == DRAW and not self.deck:
            self.settle()                       # that may have been the last card anyone could use
        return card

    # -- counting --
    def pot(self, player):
        return sum(run.points(c) for run in self.runs for c in run.cards if run.owner[c] == player)

    def finish(self, player):
        self.phase, self.out = OVER, player
        results = []
        for k, hand in enumerate(self.hands):
            pot, left = self.pot(k), sum(map(value, hand))
            results.append((pot, left, pot - left))
            self.totals[k] += pot - left
        self.rounds.append(results)

    @property
    def tied(self):
        """Who shares the lead, once a round has ended with someone at the target."""
        best = max(self.totals)
        if self.phase != OVER or best < self.target or self.champion is not None or self.totals.count(best) < 2:
            return []
        return [k for k, total in enumerate(self.totals) if total == best]

    @property
    def winners(self):
        """Who won the game, once a round has ended with someone at the target. Nobody while the
        lead is shared: then another round decides, or sudden death."""
        if self.champion is not None:
            return [self.champion]
        best = max(self.totals)
        if self.phase != OVER or best < self.target or self.tied:
            return []
        return [self.totals.index(best)]


class SuddenDeath:
    """Everyone who is tied gets three cards face down and picks one. The highest wins, aces high;
    whoever shares the highest goes on to another three cards, and the others are out."""
    def __init__(self, players, rng=None):
        self.players, self.rng = list(players), rng or random.SystemRandom()
        self.deal()

    def deal(self):
        deck = list(range(52))
        self.rng.shuffle(deck)
        self.cards = {p: [deck.pop() for _ in range(3)] for p in self.players}
        self.picks = {}                         # player -> which of the three

    def pick(self, player, i):
        if player not in self.players or player in self.picks or i not in (0, 1, 2):
            return False
        self.picks[player] = i
        return True

    @property
    def done(self):
        """Everyone has picked, so the cards are turned over."""
        return len(self.picks) == len(self.players)

    def height(self, player):
        return rank(self.cards[player][self.picks[player]]) - 1 or 13

    @property
    def best(self):
        """Who picked the highest card. More than one: a tie again."""
        if not self.done:
            return []
        top = max(map(self.height, self.players))
        return [p for p in self.players if self.height(p) == top]

    def again(self):
        """Another three cards for those who tied again."""
        if len(self.best) > 1:
            self.players = self.best
            self.deal()
