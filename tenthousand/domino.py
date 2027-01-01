"""The rules of Dominoes: Block, Draw, Cross, All Fives, and All Fives and Threes. No drawing on the screen here.

A tile is a number from 0 to 27; TILES says what is on it. The line on the table lies from left to
right, each tile with the number on its left and on its right side. A double that can be played on all
four sides (the spinner) also has a branch up and a branch down."""
import random
from collections import namedtuple

TILES = [(a, b) for a in range(7) for b in range(a, 7)]
MOST = 5                                # players
SIDES = LEFT, RIGHT, UP, DOWN = "left", "right", "up", "down"
PLAY, OVER = "play", "over"

# draws: from the boneyard when you cannot play. leave: tiles that stay there. fives, threes: what scores
# during play. spinner: "" none, "first" the first double, "cross" the double it starts with, which needs all
# four sides before anything else. tiles: how many everyone gets, by the number of players.
Kind = namedtuple("Kind", "name line draws leave fives threes spinner tiles")
KINDS = {
    "draw": Kind("Draw", "Cannot play? Take tiles from the boneyard until you can.", True, 0, False, False, "", {2: 7, 3: 5, 4: 4, 5: 3}),
    "block": Kind("Block", "Cannot play? You knock, and the next one plays.", False, 0, False, False, "", {2: 8, 3: 6, 4: 6, 5: 5}),
    "cross": Kind("Cross", "Like Draw, but the first double needs a tile on all four sides.", True, 0, False, False, "cross", {2: 7, 3: 5, 4: 4, 5: 3}),
    "fives": Kind("All Fives", "Score when the ends add up to a multiple of five.", True, 2, True, False, "first", {2: 5, 3: 5, 4: 5}),
    "threes": Kind("Fives and Threes", "Score when the ends add up to a multiple of five or of three.", True, 2, True, True, "first", {2: 5, 3: 5, 4: 5}),
}


def is_double(tile):
    return TILES[tile][0] == TILES[tile][1]


def pips(tile):
    return sum(TILES[tile])


def other(tile, n):
    """What is on the other half."""
    a, b = TILES[tile]
    return b if n == a else a


def to_five(n):
    """The nearest multiple of five."""
    return (n + 2) // 5 * 5


class Dominoes:
    def __init__(self, names, target=100, kind="draw", partners=False, muggins=False, rng=None):
        self.names, self.target, self.kind, self.rng = list(names), target, kind, rng or random.Random()
        self.rules = KINDS[kind]
        if len(names) not in self.rules.tiles:
            raise ValueError(f"{len(names)} players cannot play {kind}")
        self.partners = partners and len(names) == 4
        self.muggins = muggins and self.rules.fives         # points have to be called
        self.totals = [0] * len(names)          # partners have the same
        self.rounds = []                        # the points of each hand: [in play, at the end] by player
        self.winners = []
        self.deal()

    # -- who plays with whom --
    def side(self, p):
        """Everyone who shares the points of p."""
        return sorted((p, (p + 2) % 4)) if self.partners else [p]

    @property
    def sides(self):
        return [[0, 2], [1, 3]] if self.partners else [[p] for p in range(len(self.names))]

    # -- a hand --
    def deal(self):
        n, each = len(self.names), self.rules.tiles[len(self.names)]
        while True:                             # until somebody has a double
            tiles = list(range(28))
            self.rng.shuffle(tiles)
            self.hands = [tiles[each * p:each * (p + 1)] for p in range(n)]
            doubles = [(t, p) for p, hand in enumerate(self.hands) for t in hand if is_double(t)]
            if doubles:
                break
        self.yard = tiles[each * n:]
        self.opener, self.current = max(doubles)
        self.starter = self.current
        self.line = []                          # [tile, what is on its left, on its right]
        self.root = 0                           # which of them was the first
        self.up, self.down = [], []             # [tile, inner number, outer number], from the spinner on
        self.spinner = None                     # which tile that is
        self.phase = PLAY
        self.lacks = [set() for _ in range(n)]  # numbers everyone knows a player does not have
        self.scored = [0] * n                   # points in this hand
        self.called = None                      # [player, points] nobody has called yet
        self.missed = None                      # the same once the next tile was played: anyone else may take it
        self.last = None                        # the last tile played
        self.out = None                         # who played their last tile
        self.gain = [0] * n                     # points for the end of the hand
        self.blocked = False

    @property
    def dealer(self):
        return self.starter

    @property
    def hand(self):
        return self.hands[self.current]

    def at(self, tile):
        return next(i for i, placed in enumerate(self.line) if placed[0] == tile)

    @property
    def crossing(self):
        """The four sides of the first double come before anything else."""
        return self.rules.spinner == "cross" and len(self.line) + len(self.up) + len(self.down) < 5

    @property
    def ends(self):
        """side -> the number that can be played on there."""
        if not self.line:
            return {}
        i, n = (self.at(self.spinner), len(self.line)) if self.spinner is not None else (None, len(self.line))
        ends = {LEFT: self.line[0][1], RIGHT: self.line[-1][2]}
        if self.crossing:
            ends = {s: v for s, v in ends.items() if (i == 0 if s == LEFT else i == n - 1)}
        if i is not None and (self.crossing or 0 < i < n - 1):      # up and down come after left and right
            for side, branch in ((UP, self.up), (DOWN, self.down)):
                if not (self.crossing and branch):
                    ends[side] = branch[-1][2] if branch else self.line[i][1]
        return ends

    @property
    def count(self):
        """What the ends add up to. A double at an end counts in full, a side of the spinner once it is played on."""
        if not self.line:
            return 0
        if len(self.line) == 1:
            return pips(self.line[0][0]) + sum(self.worth(b) for b in (self.up, self.down))
        first, last = self.line[0], self.line[-1]
        return (first[1] * (1 + is_double(first[0])) + last[2] * (1 + is_double(last[0]))
                + self.worth(self.up) + self.worth(self.down))

    @staticmethod
    def worth(branch):
        return branch[-1][2] * (1 + is_double(branch[-1][0])) if branch else 0

    def points_for(self, count):
        """What an open count scores during play."""
        rules = self.rules
        return count if rules.fives and count % 5 == 0 or rules.threes and count % 3 == 0 else 0

    def places(self, tile):
        """The sides where the tile can be played now."""
        if not self.line:
            must = self.opener if not self.rules.fives else None
            return [RIGHT] if must in (None, tile) else []
        return [side for side, n in self.ends.items() if n in TILES[tile]]

    def moves(self, p=None):
        """Every (tile, side) that p could play."""
        return [(t, side) for t in self.hands[self.current if p is None else p] for side in self.places(t)]

    @property
    def can_draw(self):
        return self.phase == PLAY and self.rules.draws and len(self.yard) > self.rules.leave and not self.moves()

    @property
    def can_knock(self):
        return self.phase == PLAY and not self.moves() and not self.can_draw

    # -- moves --
    def put(self, tile, side):
        """The tile on the table, without anything that comes from it."""
        if not self.line:
            self.line.append([tile, *TILES[tile]])
        else:
            n = self.ends[side]
            far = other(tile, n)
            if side == LEFT:
                self.line.insert(0, [tile, far, n])
                self.root += 1
            elif side == RIGHT:
                self.line.append([tile, n, far])
            else:
                getattr(self, side).append([tile, n, far])
        if self.spinner is None and self.rules.spinner and is_double(tile):
            self.spinner = tile

    def play(self, tile, side):
        """Returns the points it is worth now, or None if it is not allowed."""
        p = self.current
        if self.phase != PLAY or tile not in self.hand or side not in self.places(tile):
            return None
        self.missed, self.called = self.called, None
        self.hands[p].remove(tile)
        self.put(tile, side)
        self.last = tile
        points = self.points_for(self.count)
        if points:
            self.called = [p, points]
            if not self.muggins:
                self.call(p)
        if self.phase == PLAY and not self.hands[p]:
            self.finish(p)
        elif self.phase == PLAY:
            self.advance()
        return points

    def call(self, p):
        """Take the points for the ends: your own before the next tile is played, those another player forgot
        after that. Returns [whose, points] or None."""
        if self.phase != PLAY:
            return None
        if self.called and self.called[0] == p:
            found, self.called = self.called, None
        elif self.missed and p not in self.side(self.missed[0]):
            found, self.missed = self.missed, None
        else:
            return None
        self.score(p, found[1])
        return found

    def score(self, p, points):
        self.scored[p] += points
        for k in self.side(p):
            self.totals[k] += points
        if self.totals[p] >= self.target:       # the first to get there wins at once
            self.close(p)

    def draw(self, i=None):
        """A tile from the boneyard. Returns it, or None if that is not allowed."""
        if not self.can_draw:
            return None
        self.lacks[self.current] = set(self.ends.values())
        tile = self.yard.pop(i if i is not None and 0 <= i < len(self.yard) else -1)
        self.hand.append(tile)
        return tile

    def knock(self):
        if not self.can_knock:
            return False
        self.lacks[self.current] |= set(self.ends.values())
        self.advance()
        return True

    def advance(self):
        self.current = (self.current + 1) % len(self.names)
        drawing = self.rules.draws and len(self.yard) > self.rules.leave
        if not drawing and not any(self.moves(p) for p in range(len(self.names))):
            self.blocked = True
            self.finish(self.lightest())

    # -- the end of a hand --
    def left(self, side):
        return sum(pips(t) for p in side for t in self.hands[p])

    def lightest(self):
        """Who wins a blocked hand: the fewest pips, and in a tie whoever holds the lightest single tile."""
        def rank(side):
            return self.left(side), min((pips(t), t) for p in side for t in self.hands[p])
        return min(self.sides, key=rank)[0]

    def finish(self, p):
        """The hand is over, and p has won it."""
        if self.called:                         # there is no next tile, so nobody else can take these
            self.call(self.called[0])
            if self.phase == OVER:
                return
        mine = self.side(p)
        own = self.left(mine) if self.blocked else 0
        if not self.blocked:
            self.out = p
        theirs = [self.left(side) for side in self.sides if p not in side]
        if not self.rules.fives:
            points = max(0, sum(theirs) - own)
        elif self.rules.threes:
            points = sum(n - own for n in theirs)
        else:
            points = sum(to_five(n - own) for n in theirs)
        for k in mine:
            self.gain[k] = points
            self.totals[k] += points
        self.close(p)

    def close(self, p):
        self.phase, self.best = OVER, p
        self.called = self.missed = None
        self.rounds.append([[sum(self.scored[q] for q in self.side(k)), self.gain[k]] for k in range(len(self.names))])
        if self.totals[p] >= self.target:
            self.winners = self.side(p)
