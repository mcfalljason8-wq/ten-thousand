"""Spades: bids, tricks, bags and scores. No graphics in here.

Cards are numbers as in Rummy (rummy.py): suit card // 13, rank card % 13 + 1. The jokers are 52 and 53, and
count as the two highest spades. Seats go round clockwise; seat p plays with seat p + 2. A side is a seat % 2.
"""
import random

from . import rummy as R

LITTLE, BIG = 52, 53
LEFT_OUT = 13 + 1, 26 + 1       # with jokers, the 2 of hearts and the 2 of clubs stay in the box
SPADES, HEARTS, CLUBS, DIAMONDS = range(4)
PLAYERS, TRICKS = 4, 13
BID, PLAY, OVER = "bid", "play", "over"
NIL, BLIND = 100, 200           # what those bids are worth, either way
BEHIND = 100                    # how far behind a side has to be to bid nil blind
BAGS, FINE = 10, 100            # so many bags cost that much


def suit(card):
    return SPADES if card >= LITTLE else card // 13


def height(card):
    """What beats what within a suit: 2 to 14 for the ace, 15 and 16 for the jokers."""
    return card - LITTLE + 15 if card >= LITTLE else 14 if card % 13 == 0 else card % 13 + 1


def label(card):
    return {LITTLE: "little joker", BIG: "big joker"}.get(card) or f"{R.RANKS[R.rank(card)]} of {R.SUITS[suit(card)]}"


def pack(jokers):
    return [c for c in range(54 if jokers else 52) if not (jokers and c in LEFT_OUT)]


def best(trick):
    """Which of [(player, card)] takes the trick so far."""
    led = suit(trick[0][1])
    return max(trick, key=lambda t: (suit(t[1]) == SPADES, suit(t[1]) == led, height(t[1])))


class Spades:
    def __init__(self, names, target=500, jokers=False, rng=None):
        if len(names) != PLAYERS:
            raise ValueError("Spades is for four players")
        self.names, self.target, self.jokers, self.rng = list(names), target, jokers, rng or random.Random()
        self.totals, self.bags = [0, 0], [0, 0]         # of the two sides
        self.rounds = []                                # per hand, for each side: {bid, won, nils, points, bags, fine, score}
        self.winner = None                              # the side that has won
        self.dealer = PLAYERS - 1
        self.deal()

    def deal(self):
        """The next hand. The first is dealt by seat 0, and then it goes round."""
        cards = pack(self.jokers)
        self.rng.shuffle(cards)
        self.dealer = (self.dealer + 1) % PLAYERS
        self.hands = [sorted(cards[p::PLAYERS]) for p in range(PLAYERS)]
        self.bids, self.blind, self.won = [None] * PLAYERS, [False] * PLAYERS, [0] * PLAYERS
        self.looked = [not self.trails(p) for p in range(PLAYERS)]
        self.phase, self.broken = BID, False
        self.trick, self.tricks = [], []                # [(player, card)] on the table, and those taken already
        self.current = (self.dealer + 1) % PLAYERS

    # -- who belongs together --
    @staticmethod
    def partner(p):
        return (p + 2) % PLAYERS

    def trails(self, p):
        """Far enough behind to bid nil blind."""
        return self.totals[1 - p % 2] - self.totals[p % 2] >= BEHIND

    def contract(self, side):
        """What the two of them have bid together."""
        return sum(self.bids[p] or 0 for p in (side, side + 2))

    def taken(self, side):
        return self.won[side] + self.won[side + 2]

    # -- bidding --
    def may_blind(self, p):
        return self.phase == BID and self.bids[p] is None and not self.looked[p]

    def look(self, p):
        """See one's cards, and with that no longer bid blind."""
        if not self.may_blind(p):
            return False
        self.looked[p] = True
        return True

    def bid(self, n, blind=False):
        """The one whose turn it is bids, once and for all."""
        p = self.current
        if self.phase != BID or type(n) is not int or not 0 <= n <= TRICKS or blind and (n or not self.may_blind(p)):
            return False
        if not blind and not self.looked[p]:
            return False
        self.bids[p], self.blind[p], self.looked[p] = n, bool(blind), True
        self.current = (p + 1) % PLAYERS
        if None not in self.bids:
            self.phase = PLAY                           # and it is the turn of whoever bid first
        return True

    # -- tricks --
    def legal(self, p=None):
        """The cards that may be played now."""
        hand = self.hands[self.current if p is None else p]
        if self.trick:
            led = suit(self.trick[0][1])
            return [c for c in hand if suit(c) == led] or list(hand)
        return list(hand) if self.broken else [c for c in hand if suit(c) != SPADES] or list(hand)

    def play(self, card):
        """Returns who takes the trick, or -1 if it goes on; None if that card may not be played."""
        p = self.current
        if self.phase != PLAY or card not in self.legal():
            return None
        self.hands[p].remove(card)
        self.trick.append((p, card))
        if suit(card) == SPADES:
            self.broken = True
        if len(self.trick) < PLAYERS:
            self.current = (p + 1) % PLAYERS
            return -1
        taker = best(self.trick)[0]
        self.won[taker] += 1
        self.tricks.append(self.trick)
        self.trick, self.current = [], taker
        if len(self.tricks) == TRICKS:
            self.count()
        return taker

    # -- scores --
    def result(self, side):
        """What this hand brings a side. The tricks of a nil that failed count for the partner's bid."""
        two = side, side + 2
        nils = [(p, (BLIND if self.blind[p] else NIL) * (-1 if self.won[p] else 1)) for p in two if self.bids[p] == 0]
        bid, won = self.contract(side), self.taken(side)
        made = won >= bid
        bags = won - bid if made else 0
        points = 10 * bid + bags if made else -10 * bid
        fine = FINE * ((self.bags[side] + bags) // BAGS)
        return {"bid": bid, "won": won, "nils": nils, "points": points, "bags": bags, "fine": fine,
                "score": points + sum(n for _, n in nils) - fine}

    def count(self):
        self.phase = OVER
        self.rounds.append([self.result(0), self.result(1)])
        for side, r in enumerate(self.rounds[-1]):
            self.totals[side] += r["score"]
            self.bags[side] = (self.bags[side] + r["bags"]) % BAGS
        a, b = self.totals
        if max(a, b) >= self.target and a != b:         # a tie up there: another hand
            self.winner = 0 if a > b else 1

    @property
    def winners(self):
        return [] if self.winner is None else [self.winner, self.winner + 2]
