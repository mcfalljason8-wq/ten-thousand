"""Texas Hold 'Em: cards, blinds, betting, pots and the showdown. No graphics in here.

Cards are numbered as in rummy.py: suit * 13 + rank - 1, with the ace as rank 1. Everyone
starts with the same chips, and whoever has all of them in the end wins."""
import random
from collections import Counter
from itertools import combinations

MOST = 6                        # players
PRE, FLOP, TURN, RIVER, OVER = "pre-flop", "flop", "turn", "river", "over"
NEXT = {PRE: FLOP, FLOP: TURN, TURN: RIVER}
FOLD, CHECK, CALL, RAISE = "fold", "check", "call", "raise"
HIGH, PAIR, TWO_PAIR, TRIPS, STRAIGHT, FLUSH, FULL, QUADS, STRAIGHT_FLUSH = range(9)
CHIPS = (500, 1000, 2000, 5000)         # to start with
RISES = (0, 5, 10, 20)                  # the blinds double after so many hands; 0: never


# -- what a hand is worth ----------------------------------------------------------------
def height(card):
    """2 to 14: the ace is the highest."""
    return card % 13 + 1 if card % 13 else 14


def straight_top(ranks):
    """The highest card of a straight in these heights, or 0. The ace is also a one."""
    if 14 in ranks:
        ranks = {*ranks, 1}
    for top in range(14, 4, -1):
        if top in ranks and top - 1 in ranks and top - 2 in ranks and top - 3 in ranks and top - 4 in ranks:
            return top
    return 0


def strength(cards):
    """The best five of up to seven cards as a tuple: the greater, the better the hand."""
    heights = [height(c) for c in cards]
    suits = [c // 13 for c in cards]
    flush = None
    for s in set(suits):
        if suits.count(s) >= 5:
            flush = sorted((h for h, t in zip(heights, suits) if t == s), reverse=True)
            top = straight_top(set(flush))
            if top:
                return STRAIGHT_FLUSH, top
    groups = sorted(Counter(heights).items(), key=lambda g: (-g[1], -g[0]))
    (a, n), rest = groups[0], sorted((h for h, _ in groups[1:]), reverse=True)
    if n == 4:
        return QUADS, a, *rest[:1]
    if n == 3 and len(groups) > 1 and groups[1][1] > 1:         # of two threes the lower gives the pair
        return FULL, a, max(h for h, k in groups[1:] if k > 1)
    if flush:
        return FLUSH, *flush[:5]
    top = straight_top(set(heights))
    if top:
        return STRAIGHT, top
    if n == 3:
        return TRIPS, a, *rest[:2]
    if n == 2 and len(groups) > 1 and groups[1][1] == 2:
        b = groups[1][0]
        return TWO_PAIR, a, b, *[h for h in rest if h != b][:1]
    if n == 2:
        return PAIR, a, *rest[:3]
    return HIGH, a, *rest[:4]


def best_five(cards):
    """The five of them that make the hand."""
    return max(combinations(cards, 5), key=strength)


ONE = ("", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "jack", "queen", "king", "ace")


def many(h):
    return "sixes" if h == 6 else ONE[h] + "s"


def describe(value):
    """'Two pair, kings and fours'"""
    kind, a, *more = value
    if kind == STRAIGHT_FLUSH:
        return "Royal flush" if a == 14 else f"Straight flush, {ONE[a]} high"
    return {HIGH: lambda: f"{ONE[a].title()} high", PAIR: lambda: f"Pair of {many(a)}",
            TWO_PAIR: lambda: f"Two pair, {many(a)} and {many(more[0])}", TRIPS: lambda: f"Three {many(a)}",
            STRAIGHT: lambda: f"Straight, {ONE[a]} high", FLUSH: lambda: f"Flush, {ONE[a]} high",
            FULL: lambda: f"Full house, {many(a)} over {many(more[0])}", QUADS: lambda: f"Four {many(a)}"}[kind]()


# -- the game ----------------------------------------------------------------------------
def blinds_for(chips):
    """The first small and big blind: fifty big blinds for everyone."""
    return chips // 100, chips // 50


class Holdem:
    """One game: hands are dealt until one player has all the chips.

    Whoever is to act is current. When a betting round has ended current is None, and go_on()
    deals the next cards or settles the hand."""
    def __init__(self, names, chips=1000, rise=10, ante=False, rng=None, blinds=None, limit=False):
        """blinds: (small, big) other than the usual ones for these chips. ante: how many chips, or True for half
        a small blind. limit: nobody may raise by more than what is in the pot."""
        self.names, self.chips, self.rise, self.ante = list(names), chips, rise, ante
        self.blinds, self.limit = blinds or blinds_for(chips), limit
        self.rng = rng or random.SystemRandom()
        n = len(self.names)
        self.stacks = [chips] * n
        self.gone = {}                          # player -> (hand in which they lost their last chips, chips they began it with)
        self.hand_no = 0
        self.button = -1                        # whoever makes the game has the button first
        self.deal()

    # -- seats --
    def around(self, start):
        """Everyone in this hand, clockwise, beginning left of start."""
        n = len(self.names)
        return [p for p in ((start + 1 + k) % n for k in range(n)) if p in self.dealt]

    @property
    def royals(self):
        """Who has a royal flush and has not folded, whether they have to show it or not."""
        return [p for p in self.live if len(self.board) > 2 and all(c < 52 for c in self.hands[p])
                and strength(self.hands[p] + self.board) == (STRAIGHT_FLUSH, 14)]

    @property
    def live(self):
        """Who has not folded."""
        return [p for p in self.dealt if p not in self.folded]

    @property
    def able(self):
        """Who can still bet."""
        return [p for p in self.live if self.stacks[p]]

    @property
    def level(self):
        """How often the blinds have doubled."""
        return min(20, (self.hand_no - 1) // self.rise) if self.rise else 0

    @property
    def until_rise(self):
        """How many more hands there are at these blinds, with this one, or 0 if they stay."""
        return self.rise - (self.hand_no - 1) % self.rise if self.rise else 0

    @property
    def dealer(self):
        return self.button

    # -- a hand --
    def deal(self):
        self.hand_no += 1
        n = len(self.names)
        self.dealt = [p for p in range(n) if self.stacks[p]]
        self.button = next(p for p in ((self.button + 1 + k) % n for k in range(n)) if self.stacks[p])
        self.deck = list(range(52))
        self.rng.shuffle(self.deck)
        self.began = list(self.stacks)
        self.board, self.burnt = [], []
        self.hands = [[] for _ in range(n)]
        self.folded = set()
        self.bets = [0] * n                     # in this betting round
        self.put = [0] * n                      # in the whole hand
        self.met = {}                           # player -> the highest bet when they last acted in this round
        self.raises = [0] * n                   # how often each bet or raised in this hand: everyone saw it
        self.won = [0] * n                      # what each got out of the pots, once the hand is over
        self.results = []                       # per pot: (chips, who won it)
        self.values = {}                        # player -> what they showed, after a showdown
        self.back = None                        # (player, chips) of a bet nobody called, after the round it was in
        self.last_raiser = None
        first = self.around(self.button)
        for _ in range(2):
            for p in first:                     # left of the button first, the button last
                self.hands[p].append(self.deck.pop())
        scale = 2 ** self.level
        self.small, self.big = (b * scale for b in self.blinds)
        self.ante_now = max(1, self.small // 2) if self.ante is True else self.ante * scale
        for p in self.dealt:                    # antes go straight to the middle
            self.pay(p, self.ante_now, False)
        # With only two left the button has the small blind and acts first, as everywhere.
        self.sb, self.bb = (self.button, first[0]) if len(first) == 2 else first[:2]
        self.pay(self.sb, self.small)
        self.pay(self.bb, self.big)
        self.phase, self.high, self.step = PRE, self.big, self.big      # step: the least a raise may add
        self.turn_after(self.bb)

    def pay(self, p, chips, bet=True):
        chips = min(chips, self.stacks[p])
        self.stacks[p] -= chips
        self.put[p] += chips
        if bet:
            self.bets[p] += chips
        return chips

    @property
    def pot(self):
        """Everything that was put in, the bets of this round as well."""
        return sum(self.put)

    @property
    def middle(self):
        """What lies in the middle, without the bets of this round."""
        return sum(self.put) - sum(self.bets)

    def turn_after(self, p):
        """The next one who has something to decide, or None once the betting round is over."""
        self.current = None
        if len(self.live) < 2:
            return
        able = self.able
        if len(able) == 1 and self.bets[able[0]] >= max(self.bets[q] for q in self.live if q != able[0]):
            return                              # nobody is left to bet against
        self.current = next((q for q in self.around(p) if self.stacks[q] and q not in self.folded
                             and (q not in self.met or self.bets[q] < self.high)), None)

    # -- acting --
    @property
    def to_call(self):
        p = self.current
        return 0 if p is None else min(self.stacks[p], max(0, self.high - self.bets[p]))

    @property
    def can_raise(self):
        """Not when nobody could call it, and not again after a short all-in that was no full raise."""
        p = self.current
        return (p is not None and self.stacks[p] > self.to_call and len(self.able) > 1
                and (p not in self.met or self.high - self.met[p] >= self.step))

    @property
    def raise_range(self):
        """(least, most) to raise to, counted with what one has bet in this round. Going all in is always possible."""
        p = self.current
        most = self.bets[p] + self.stacks[p]
        if self.limit:                          # call first, and then as much again as there is in the pot
            most = min(most, self.high + max(self.step, self.pot + self.to_call))
        return min(most, self.high + self.step), most

    def act(self, do, to=0):
        """Returns the chips that went in, or None if it is not allowed."""
        p = self.current
        if p is None:
            return None
        chips, call = 0, self.to_call
        if do == FOLD:
            self.folded.add(p)
        elif do == CHECK:
            if call:
                return None
        elif do == CALL:
            if not call:
                return None
            chips = self.pay(p, call)
        elif do == RAISE:
            if not self.can_raise or type(to) is not int:
                return None
            least, most = self.raise_range
            if not least <= to <= most:
                return None
            chips = self.pay(p, to - self.bets[p])
            self.step = max(self.step, to - self.high)
            self.high = to
            self.raises[p] += 1
            self.last_raiser = p
        else:
            return None
        self.met[p] = self.high
        self.turn_after(p)
        if self.current is None:
            self.call_off()
        return chips

    def quit(self, p):
        """Someone gets up from the table: their hand is folded and what they bet stays in the pot.
        Returns the chips they take along."""
        if self.phase != OVER and p in self.live:
            self.folded.add(p)
            if self.current == p:
                self.turn_after(p)
                over = self.current is None
            elif self.current is not None:      # perhaps nobody is left to bet against
                q = self.current
                over = len(self.live) < 2 or len(self.able) == 1 and self.bets[q] >= max(
                    self.bets[o] for o in self.live if o != q)
                if over:
                    self.current = None
            else:
                over = False                    # the round had ended already
            if over:
                self.call_off()
        chips, self.stacks[p] = self.stacks[p], 0
        self.gone.setdefault(p, (self.hand_no, self.began[p]))
        return chips

    def buy(self, p):
        """New chips for someone who has none, between two hands."""
        if self.phase != OVER or self.stacks[p] or self.winners:
            return False
        self.stacks[p] = self.chips
        self.gone.pop(p, None)
        return True

    def call_off(self):
        """A betting round is over: whatever nobody matched goes back to its owner."""
        self.back = None
        order = sorted(self.dealt, key=lambda q: self.bets[q])
        top, extra = order[-1], self.bets[order[-1]] - self.bets[order[-2]]
        if extra and top in self.live:
            self.bets[top] -= extra
            self.put[top] -= extra
            self.stacks[top] += extra
            self.back = top, extra

    # -- on to the next cards --
    @property
    def showing(self):
        """Nobody can bet any more, so those who are left turn their cards over."""
        return len(self.live) > 1 and (self.phase == OVER or self.current is None and len(self.able) < 2)

    def go_on(self):
        """After a betting round: burn one and deal the next cards, or settle the hand. Returns the new phase."""
        if self.phase == OVER or self.current is not None:
            return None
        self.bets = [0] * len(self.names)
        self.high, self.step, self.met, self.back = 0, self.big, {}, None
        if len(self.live) < 2 or self.phase == RIVER:
            self.settle()
            return OVER
        self.phase = NEXT[self.phase]
        self.burnt.append(self.deck.pop())
        for _ in range(3 if self.phase == FLOP else 1):
            self.board.append(self.deck.pop())
        self.turn_after(self.button)
        return self.phase

    def pots(self):
        """[(chips, who can win them)]: the main pot first, then the side pots for those who put in more."""
        found, done = [], 0
        for level in sorted({self.put[p] for p in self.live}):
            chips = sum(min(put, level) - min(put, done) for put in self.put)
            who = [p for p in self.live if self.put[p] >= level]
            if chips:
                found.append((chips, who))
            done = level
        extra = sum(max(0, put - done) for put in self.put)     # from those who folded; only without a showdown
        if extra:
            found[-1] = found[-1][0] + extra, found[-1][1]
        return found

    def settle(self):
        """Everyone's best hand is compared, pot by pot. Whoever is alone does not show anything."""
        live = self.live
        if len(live) > 1:
            self.values = {p: strength(self.hands[p] + self.board) for p in live}
        for chips, who in self.pots():
            best = max((self.values[p] for p in who), default=None) if self.values else None
            winners = [p for p in self.around(self.button) if p in who and (best is None or self.values[p] == best)]
            share, odd = divmod(chips, len(winners))
            for k, p in enumerate(winners):     # odd chips go to those first left of the button
                self.won[p] += share + (k < odd)
            self.results.append((chips, winners))
        for p in self.dealt:
            self.stacks[p] += self.won[p]
            if not self.stacks[p] and p not in self.gone:
                self.gone[p] = self.hand_no, self.began[p]
        self.phase = OVER

    @property
    def winners(self):
        """Who won the game: the last one with chips."""
        left = [p for p, chips in enumerate(self.stacks) if chips]
        return left if self.phase == OVER and len(left) == 1 else []

    def standing(self, p):
        """To compare how players did: more is better."""
        return (1, self.stacks[p], 0) if p not in self.gone else (0, *self.gone[p])
