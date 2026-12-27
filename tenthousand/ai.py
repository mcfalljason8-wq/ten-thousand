"""Computer player: weighs the points in hand against the odds of busting."""
from collections import Counter
from functools import lru_cache
from itertools import combinations_with_replacement
from math import factorial, prod

from .rules import best, options


@lru_cache(maxsize=None)
def odds(n, rules):
    """(chance n dice score something, average best score when they do)."""
    hits = total = 0
    for dice in combinations_with_replacement(range(1, 7), n):
        ways = factorial(n) // prod(factorial(c) for c in Counter(dice).values())
        points = best(dice, rules)[1]
        if points:
            hits += ways
            total += ways * points
    return hits / 6 ** n, total / hits


def _best_plan(game):
    """(what it is worth, whether to bank, faces to keep) for the best ordinary move."""
    player = game.player
    target = game.leader_total - player.total if game.final_by is not None else 0
    choices = []
    for keep, points in options(game.values.values(), game.rules):
        have = game.turn_points + points
        left = len(game.active) - len(keep) or 6
        chance, gain = odds(left, game.rules)
        roll_worth = chance * (have + gain)
        may_stop = game.can_bank(have) and have >= target
        stop = may_stop and (have >= roll_worth or player.total + have >= 10_000)
        choices.append((have if stop else roll_worth, stop, keep))
    return max(choices, key=lambda c: c[0])


def wants_straight(game):
    """Whether re-rolling one die for a straight beats every ordinary move."""
    if game.straight_chance() is None:
        return False
    have = game.turn_points + 1500
    chance, gain = odds(6, game.rules)
    return max(have, chance * (have + gain)) / 6 > _best_plan(game)[0]


def decide(game):
    """Returns (dice to keep, whether to bank afterwards)."""
    _, stop, keep = _best_plan(game)
    wanted, dice = Counter(keep), []
    for die, face in game.values.items():
        if wanted[face]:
            wanted[face] -= 1
            dice.append(die)
    return dice, stop
