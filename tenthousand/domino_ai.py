"""How the computer plays Dominoes. It looks only at what a person in its seat could see: its own tiles,
the table, how many tiles everyone holds, and at which ends the others had to draw or knock."""
from dataclasses import dataclass

from .domino import SIDES, TILES, is_double, other, pips


@dataclass(frozen=True)
class Level:
    name: str
    slip: float                 # how often it just plays something
    greed: float                # how much it cares for points during play
    plan: float                 # and for being able to play again
    guard: float                # and for what it leaves to the others
    calls: tuple                # seconds until it calls points somebody forgot
    notice: float               # how often it notices them
    honest: float               # how often it remembers to call its own


EASY = Level("Easy", .3, .5, 0, 0, (2.6, 5), .35, .8)
MEDIUM = Level("Medium", .06, 1, .6, 0, (2, 4), .65, .94)
HARD = Level("Hard", 0, 1, 1, 1, (1.4, 3), .92, 1)
LEVELS = {"easy": EASY, "medium": MEDIUM, "hard": HARD}


class Look:
    """The table after one move, without touching the game."""
    def __init__(self, game, tile, side):
        self.game = game
        keep = [list(map(list, game.line)), list(map(list, game.up)), list(map(list, game.down)), game.root, game.spinner]
        game.put(tile, side)
        self.ends, self.count = game.ends, game.count
        self.tips = self.weights()
        game.line, game.up, game.down, game.root, game.spinner = keep

    def weights(self):
        """side -> what that end counts now."""
        g = self.game
        if not g.rules.fives:
            return {}
        if len(g.line) == 1:
            a, b = TILES[g.line[0][0]]
            return {"left": a, "right": b} if a != b else {"left": 0, "right": 0}
        first, last = g.line[0], g.line[-1]
        return {"left": first[1] * (1 + is_double(first[0])), "right": last[2] * (1 + is_double(last[0])),
                "up": g.worth(g.up), "down": g.worth(g.down)}

    def reply(self, tile, side):
        """The points for a tile that somebody plays there next."""
        n = self.ends[side]
        far = 2 * n if is_double(tile) else other(tile, n)
        return self.game.points_for(self.count - self.tips.get(side, 0) + far)


def unseen(game, p):
    """The tiles p cannot see."""
    seen = {t for t, *_ in (*game.line, *game.up, *game.down)} | set(game.hands[p])
    return [t for t in range(28) if t not in seen]


def has(game, tile, p, pool):
    """How likely player p holds a tile, for someone who only sees the table."""
    if game.lacks[p] & set(TILES[tile]):
        return 0
    could = sum(not game.lacks[p] & set(TILES[t]) for t in pool)
    return min(1, len(game.hands[p]) / could) if could else 0


def value(game, tile, side, level, p, pool):
    """How good it is for p to play this now."""
    look, rest = Look(game, tile, side), [t for t in game.hands[p] if t != tile]
    fives = game.rules.fives
    score = level.greed * game.points_for(look.count) + (.12 if fives else .3) * pips(tile) + (1.5 if is_double(tile) else 0)
    if not rest:
        return score + 100
    ends = set(look.ends.values())
    if level.plan:
        follow = sum(bool(ends & set(TILES[t])) for t in rest)
        kinds = len({n for t in rest for n in TILES[t]})
        score += level.plan * (3.2 * min(2, follow) / 2 + 1.2 * follow / len(rest) + .25 * kinds - (2.5 if not follow else 0))
    if level.guard:
        n, mate = len(game.names), set(game.side(p))
        for ahead in range(1, n):
            q = (p + ahead) % n
            chances = [(has(game, t, q, pool), t) for t in pool]
            stuck, best = 1.0, []
            for chance, t in chances:
                fits = [s for s, v in look.ends.items() if v in TILES[t]]
                if fits and chance:
                    stuck *= 1 - chance
                    best.append((max(look.reply(t, s) for s in fits), chance))
            friend = -1 if q in mate else 1
            near = 3.0 if len(game.hands[q]) <= 2 else 1.6
            score += friend * level.guard * near * stuck / ahead        # they cannot play: good if they are not with me
            if fives and ahead == 1:            # the best answer they are likely to have
                left, fear = 1.0, 0.0
                for points, chance in sorted(best, reverse=True):
                    fear += left * chance * points
                    left *= 1 - chance
                score -= friend * level.guard * .75 * fear
    return score


def choose(game, rng, level):
    """(tile, side) to play, or None if there is nothing."""
    moves = sorted(game.moves(), key=lambda m: (m[0], SIDES.index(m[1])))
    if not moves:
        return None
    if len(moves) == 1 or rng.random() < level.slip:
        return rng.choice(moves)
    p = game.current
    pool = unseen(game, p)
    return max(moves, key=lambda m: value(game, *m, level, p, pool) + rng.random() * .01)
