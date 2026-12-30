"""Scoring rules for 10,000. No graphics in here."""
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import product

WINNING_SCORE = 10_000
LEVELS = ("easy", "medium", "hard")
FACE_NAMES = ("", "1s", "2s", "3s", "4s", "5s", "6s")
KIND_NAMES = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six"}


@dataclass(frozen=True)
class Rules:
    house: bool = False            # master switch; everything below needs it on
    full_house: bool = True
    three_pairs: bool = True
    four_plus_pair: bool = True
    two_triples: bool = True
    small_straight: bool = True
    chase_straight: bool = True    # one die off a straight: may re-roll it, miss = bust
    opening: bool = True           # minimum first score to get on the board
    opening_score: int = 500
    # How the computers play. Makes no difference to what dice are worth, so not to what is cached either.
    level: str = field(default="medium", compare=False)

    def on(self, name):
        return self.house and getattr(self, name)

    @property
    def opening_min(self):
        return self.opening_score if self.on("opening") else 0


@dataclass(frozen=True)
class Score:
    points: int
    parts: tuple   # ((label, points), ...)


def kind_value(face, n):
    """Three of a kind is face x 100, or 1,000 for 1s; each extra die doubles it."""
    base = 1000 if face == 1 else face * 100
    return base * 2 ** (n - 3)


def _melds(counts, rules):
    """Yield (label, points, dice used per face) for each combination available."""
    def used(**faces):
        return tuple(faces.get(f"f{i}", 0) for i in range(1, 7))

    if counts[0]:
        yield "1", 100, used(f1=1)
    if counts[4]:
        yield "5", 50, used(f5=1)
    for face in range(1, 7):
        for n in range(3, counts[face - 1] + 1):
            yield (f"{KIND_NAMES[n]} {FACE_NAMES[face]}", kind_value(face, n),
                   used(**{f"f{face}": n}))
    if min(counts) >= 1:
        yield "Straight", 1500, (1,) * 6
    if not rules.house:
        return
    if rules.small_straight:
        for run in ((1, 1, 1, 1, 1, 0), (0, 1, 1, 1, 1, 1)):
            if all(c >= r for c, r in zip(counts, run)):
                yield "Small straight", 500, run
    # The remaining patterns use exactly the dice they are made of.
    shape = sorted((c for c in counts if c), reverse=True)
    if rules.full_house and shape == [3, 2]:
        yield "Full house", max(500, kind_value(counts.index(3) + 1, 3)), counts
    if rules.three_pairs and shape == [2, 2, 2]:
        yield "Three pairs", 1000, counts
    if rules.four_plus_pair and shape == [4, 2]:
        yield "Four of a kind + pair", kind_value(counts.index(4) + 1, 4) + 500, counts
    if rules.two_triples and shape == [3, 3]:
        value = sum(kind_value(i + 1, 3) for i, c in enumerate(counts) if c)
        yield "Two three of a kinds", value + 1500, counts


@lru_cache(maxsize=None)
def _exact(counts, rules):
    """Best score that uses every die in counts, or None if some die is dead weight."""
    if not any(counts):
        return 0, ()
    best = None
    for label, points, used in _melds(counts, rules):
        rest = _exact(tuple(c - u for c, u in zip(counts, used)), rules)
        if rest is not None and (best is None or points + rest[0] > best[0]):
            best = points + rest[0], ((label, points),) + rest[1]
    return best


def _counts(dice):
    c = Counter(dice)
    return tuple(c.get(f, 0) for f in range(1, 7))


def score(dice, rules):
    """Score a selection. None unless every selected die contributes."""
    if not dice:
        return None
    found = _exact(_counts(dice), rules)
    if found is None:
        return None
    parts, singles = [], Counter()
    for label, points in found[1]:
        if label in ("1", "5"):
            singles[label] += 1
        else:
            parts.append((label, points))
    for label, each in (("1", 100), ("5", 50)):
        n = singles[label]
        if n:
            parts.append((label if n == 1 else f"{KIND_NAMES[n]} {label}s", each * n))
    return Score(found[0], tuple(parts))


@lru_cache(maxsize=None)
def _options(counts, rules):
    out = []
    for sub in product(*(range(c + 1) for c in counts)):
        if any(sub):
            found = _exact(sub, rules)
            if found:
                out.append((sub, found[0]))
    return tuple(out)


def options(dice, rules):
    """Every legal way to keep dice from this throw, as (dice tuple, points)."""
    return [(tuple(f + 1 for f in range(6) for _ in range(sub[f])), points)
            for sub, points in _options(_counts(dice), rules)]


def best(dice, rules):
    """Highest scoring keep; on a tie, the one leaving more dice to roll."""
    found = options(dice, rules)
    return max(found, key=lambda o: (o[1], -len(o[0])), default=((), 0))
