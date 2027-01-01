"""How the computer plays Spades. It looks only at what a person in its seat could see: its own cards, the
bids, the tricks so far, and who could not follow suit."""
from dataclasses import dataclass

from .spades import BID, PLAYERS, SPADES, TRICKS, best, height, pack, suit


@dataclass(frozen=True)
class Level:
    name: str
    slip: float                 # how often it just plays something
    blur: float                 # how far its bids are off
    brave: float                # how readily it bids one more
    nil: float                  # the risk it takes with a nil, 0 for never
    counts: bool                # remembers which cards are gone, and who is out of a suit
    duck: bool                  # stays away from bags
    hunt: bool                  # goes after the bids of the others


EASY = Level("Easy", .12, .8, .45, 0, False, False, False)
MEDIUM = Level("Medium", .04, .4, .45, .55, True, True, False)
HARD = Level("Hard", 0, 0, .65, .65, True, True, True)
LEVELS = {"easy": EASY, "medium": MEDIUM, "hard": HARD}


# ---- bidding ------------------------------------------------------------------------------
def worth(hand, jokers=False):
    """About how many tricks these cards take."""
    suits = [sorted((height(c) for c in hand if suit(c) == s), reverse=True) for s in range(4)]
    spades, total = suits[SPADES], 0.0
    top = 16 if jokers else 14
    small = 0
    for i, h in enumerate(spades):
        above = top - h - i                     # higher spades that others hold
        if above <= 0:
            total += 1
        elif i >= above:                        # enough below it to wait for them
            total += .85 if above == 1 else .65
        elif i >= 3:
            total += .75                        # long spades take tricks by themselves
        else:
            small += 1
    for s in range(1, 4):
        cards, n = suits[s], len(suits[s])
        for i, h in enumerate(cards):
            if h == 14:
                total += .95 if n <= 5 else .7
            elif h == 13:
                total += (.85 if 14 in cards else .6 if n > 1 else .25) * (1 if n <= 5 else .6)
            elif h == 12 and n > 2:
                total += .45 if 14 in cards or 13 in cards else .2
        ruffs = min(small, max(0, 3 - n))       # a short suit lets the small spades win
        total += ruffs * (.55 if n else .8)
        small -= ruffs
    return max(0.0, total - .4) if jokers else total       # two more trumps about: less is certain


def danger(hand):
    """About how many tricks these cards would be made to take when trying for none."""
    risk = 0.0
    for s in range(4):
        cards = sorted(height(c) for c in hand if suit(c) == s)
        for i, h in enumerate(cards[:4]):
            if s == SPADES:
                risk += max(0, h - 5 - i) * .07 + (1 if h > 13 else .5 if h == 13 else 0)
            else:
                risk += max(0, h - 5 - 2.6 * i) * (.05 if len(cards) > 2 else .035)
        if s == SPADES and len(cards) > 4:
            risk += .6 * (len(cards) - 4)
    return risk


def blind(game, level, rng):
    """Whether to bid nil without looking: only when nothing else is likely to help."""
    me, side = game.current, game.current % 2
    theirs, ours = game.totals[1 - side], game.totals[side]
    mate = game.bids[game.partner(me)]
    return level.nil > 0 and mate != 0 and game.target - theirs <= 90 and theirs - ours >= 200 and rng.random() < level.nil


def choose_bid(game, rng, level):
    """The bid of whose turn it is. Its cards have been looked at."""
    me = game.current
    hand, mate = game.hands[me], game.bids[game.partner(me)]
    sure = worth(hand, game.jokers)
    found = sure + rng.uniform(-level.blur, level.blur)
    if level.nil and mate != 0 and sure < 2.4 and danger(hand) < level.nil:
        return 0
    n = int(found + level.brave)
    if level.hunt:
        others = [b for b in game.bids if b is not None]
        if len(others) == PLAYERS - 1:          # last: a few tricks nobody asked for are left over, or too many were
            spare = TRICKS - sum(others) - found
            n = int(found + level.brave + (.15 if spare > 1 else -.15 if spare < -.5 else 0))
        side = me % 2
        if mate is not None and game.totals[side] + 10 * (mate + n) >= game.target > game.totals[1 - side] + 60:
            n = max(1, min(n, -(-(game.target - game.totals[side]) // 10) - mate))      # enough to win with
    return max(1, min(TRICKS, n))


# ---- playing ------------------------------------------------------------------------------
class Table:
    """What someone in that seat knows."""
    def __init__(self, game, level):
        self.game, self.me = game, game.current
        self.hand = game.hands[self.me]
        self.mate = game.partner(self.me)
        self.others = [p for p in range(PLAYERS) if p % 2 != self.me % 2]
        gone = [t for trick in (*game.tricks, game.trick) for t in trick] if level.counts else list(game.trick)
        seen = {c for _, c in gone} | set(self.hand)
        self.out = [c for c in pack(game.jokers) if c not in seen]          # held by the others, or forgotten
        self.void = {(p, s): False for p in range(PLAYERS) for s in range(4)}
        if level.counts:
            for trick in (*game.tricks, game.trick):
                for p, c in trick[1:]:
                    if suit(c) != suit(trick[0][1]):
                        self.void[p, suit(trick[0][1])] = True

    def above(self, card):
        """How many cards of its suit that are still out beat it."""
        return sum(suit(c) == suit(card) and height(c) > height(card) for c in self.out)

    def left(self, s):
        return sum(suit(c) == s for c in self.out)

    def ruffed(self, s, players):
        """Whether one of them might trump that suit."""
        return s != SPADES and self.left(SPADES) > 0 and any(
            self.void[p, s] and not self.void[p, SPADES] for p in players) or s != SPADES and self.left(s) < 3

    def cost(self, card):
        """What one gives away with a card: small ones first, spades last."""
        return height(card) + (20 if suit(card) == SPADES else 0) + (6 if not self.above(card) else 0)


def choose(game, rng, level):
    """The card to play."""
    cards = game.legal()
    if len(cards) == 1:
        return cards[0]
    if rng.random() < level.slip:
        return rng.choice(cards)
    t = Table(game, level)
    me, mate = t.me, t.mate
    if game.bids[me] == 0 and not game.won[me]:
        return play_nil(game, t, cards)
    side = me % 2
    need = game.contract(side) - game.taken(side)
    theirs = game.contract(1 - side) - game.taken(1 - side)
    left = TRICKS - len(game.tricks)
    if game.bids[mate] == 0 and not game.won[mate]:
        return cover(game, t, cards, need)
    prey = [p for p in t.others if game.bids[p] == 0 and not game.won[p]]
    if prey and (level.hunt or level.counts and need <= 0):
        chosen = hunt(game, t, cards, prey, need, left)
        if chosen is not None:
            return chosen
    # Take tricks as long as we need them, or as long as the others can still be set.
    eager = need > 0 or not level.duck or level.hunt and 0 < theirs and left - theirs <= 1
    if level.hunt and need <= 0 and game.bags[side] - need >= 9 and theirs < left:
        eager = False
    if not eager:
        return duck(game, t, cards)
    return lead(t, cards, need, left) if not game.trick else follow(game, t, cards)


def lead(t, cards, need, left):
    def value(c):
        s, above, n = suit(c), t.above(c), sum(suit(x) == suit(c) for x in t.hand)
        if s == SPADES:
            if above:
                return -6 - height(c) * .1 + (3 if n >= 5 and height(c) < 11 else 0)
            return 4 if n >= 4 or need >= left - 1 else 1          # high spades wait, unless there are many
        if not above:
            return 2 if t.ruffed(s, t.others) else 9 - n * .3
        if t.void[t.mate, s] and not t.void[t.mate, SPADES] and t.left(SPADES):
            return 5 - height(c) * .1                               # the partner can trump it
        keeps = any(height(x) == 13 and suit(x) == s for x in t.hand)
        return (1 if n <= 2 else 0) - height(c) * .15 - (2.5 if keeps and n > 1 else 0) - (1 if t.ruffed(s, t.others) else 0)
    return max(cards, key=value)


def follow(game, t, cards):
    trick = game.trick
    who, high = best(trick)
    later = [p for p in ((t.me + k) % PLAYERS for k in range(1, PLAYERS - len(trick)))]
    foes = [p for p in later if p in t.others]
    wins = [c for c in cards if best([*trick, (t.me, c)])[0] == t.me]
    low = min(cards, key=t.cost)
    led = suit(trick[0][1])
    if not wins:
        return low

    def holds(card):
        """Whether those after me will hardly beat it."""
        if suit(card) == SPADES and led != SPADES:
            return not any(t.void[p, led] for p in foes) or not t.above(card)
        return not t.above(card) and not t.ruffed(led, foes)
    if who == t.mate and (not foes or holds(high)):
        return low
    if not foes:
        return min(wins, key=t.cost)
    if suit(wins[0]) == SPADES and led != SPADES:       # trumping: as low as will do
        return min(wins, key=height)
    sure = [c for c in wins if not t.above(c)]
    if sure:
        return min(sure, key=height)
    if len(trick) == 1:                                 # second hand low
        return low
    if who == t.mate and height(high) >= 11:
        return low
    return max(wins, key=height) if led != SPADES else min(wins, key=height)


def duck(game, t, cards):
    """Take nothing more, and get rid of what would."""
    if not game.trick:
        return min(cards, key=lambda c: (sum(suit(x) == suit(c) and height(x) < height(c) for x in t.out), height(c)))
    lose = [c for c in cards if best([*game.trick, (t.me, c)])[0] != t.me]
    if lose:
        return max(lose, key=lambda c: (suit(c) == SPADES, height(c)))
    if len(game.trick) == PLAYERS - 1:
        return max(cards, key=height)                   # it is mine anyway
    return min(cards, key=height)


def play_nil(game, t, cards):
    if not game.trick:
        def risk(c):
            lower = sum(suit(x) == suit(c) and height(x) < height(c) for x in t.out)
            return (lower / max(1, t.left(suit(c))) if t.left(suit(c)) else 2, height(c))
        return min(cards, key=risk)
    lose = [c for c in cards if best([*game.trick, (t.me, c)])[0] != t.me]
    if not lose:
        return max(cards, key=height) if len(game.trick) == PLAYERS - 1 else min(cards, key=height)
    if suit(lose[0]) == suit(game.trick[0][1]):
        return max(lose, key=height)

    def burden(c):                                      # throwing away: what is most likely to take a trick one day
        s = suit(c)
        mine = sorted(height(x) for x in t.hand if suit(x) == s)
        return height(c) + (8 if s == SPADES else 0) - 2.5 * mine.index(height(c))
    return max(lose, key=burden)


def cover(game, t, cards, need):
    """My partner has bid nil: take what they would have to."""
    trick = game.trick
    if not trick:
        def value(c):
            s, above = suit(c), t.above(c)
            return height(c) - 2 * above + (6 if t.void[t.mate, s] else 0) - (5 if s == SPADES and above else 0)
        return max(cards, key=value)
    who, high = best(trick)
    wins = [c for c in cards if best([*trick, (t.me, c)])[0] == t.me]
    low = min(cards, key=t.cost)
    played = any(p == t.mate for p, _ in trick)
    if not wins:
        return low
    if who == t.mate:
        return min(wins, key=height) if len(trick) == PLAYERS - 1 else max(wins, key=height)
    if played:                                          # the partner is safe here
        return follow(game, t, cards) if need > 0 else low
    return max(wins, key=height)                        # the partner comes after me


def hunt(game, t, cards, prey, need, left):
    """The others try for no trick at all: make them take one. None to play as always."""
    if not game.trick:
        if need >= left:
            return None
        def value(c):
            lower = sum(suit(x) == suit(c) and height(x) < height(c) for x in t.out)
            return lower + height(c) * .1 + (20 if all(t.void[p, suit(c)] for p in prey) else 0) + (4 if suit(c) == SPADES else 0)
        return min(cards, key=value)
    who, _ = best(game.trick)
    if who in prey:
        under = [c for c in cards if best([*game.trick, (t.me, c)])[0] == who]
        return max(under, key=lambda c: (suit(c) != SPADES, height(c))) if under else None
    return None
