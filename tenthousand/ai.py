"""Computer players. All three know the rules equally well; what differs is when they stop.

easy    plays it safe: takes everything that scores and banks early
medium  weighs the points in hand against the odds of the next roll, on the careful side
hard    also counts on the rolls after that one, so it dares more, and in the final round goes for the win
"""
from collections import Counter
from functools import lru_cache
from itertools import combinations_with_replacement
from math import factorial, prod

from .rules import best, options

# What the players are told about them.
STYLES = {"easy": "Plays it safe and banks early.", "medium": "Takes a chance now and then.",
          "hard": "Knows the odds, and gambles when it pays."}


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


@lru_cache(maxsize=None)
def _throws(n, rules):
    """[(chance, ((points, dice left to roll), ...))]: what n dice can give. Throws that offer the
    same choices are taken together, and choices that are worse in every way are left out."""
    found = Counter()
    for dice in combinations_with_replacement(range(1, 7), n):
        most = {}
        for keep, points in options(dice, rules):
            left = n - len(keep) or 6
            most[left] = max(points, most.get(left, 0))
        good = tuple(sorted((points, left) for left, points in most.items()
                            if not any(p >= points and k > left for k, p in most.items())))
        found[good] += factorial(n) // prod(factorial(c) for c in Counter(dice).values())
    return [(ways / 6 ** n, choices) for choices, ways in found.items() if choices]


class Outlook:
    """What a turn is worth when it is played well to its end. worth(points) says what it is worth
    to bank them, or None if that is not allowed. Past far, it banks."""
    def __init__(self, rules, worth, far):
        self.rules, self.worth, self.far, self.known = rules, worth, far, {}

    def roll(self, have, n):
        """Having so many points and throwing n dice."""
        if (have, n) not in self.known:
            self.known[have, n] = sum(chance * max(self.best(have + points, left) for points, left in choices)
                                      for chance, choices in _throws(n, self.rules))
        return self.known[have, n]

    def best(self, have, n):
        bank = self.worth(have)
        if have >= self.far and bank is not None:
            return bank
        return max(self.roll(have, n), bank or 0)


@lru_cache(maxsize=32)
def _outlook(rules, least):
    """For an ordinary turn, where one needs at least so many points to bank."""
    return Outlook(rules, lambda have: have if have >= least else None, 4000)


@lru_cache(maxsize=32)
def _last_turn(rules, target, least):
    """For the final round: the chance to win. A tie is half a win."""
    return Outlook(rules, lambda have: None if have < least else 1 if have > target else .5 if have == target else 0,
                   max(target + 50, least))


def _view(game):
    player = game.player
    least = 1 if game.on_board(player) else game.rules.opening_min
    if game.final_by is not None:
        return _last_turn(game.rules, game.leader_total - player.total, least)
    return _outlook(game.rules, least)


def _hard_plan(game):
    view, choices = _view(game), []
    for keep, points in options(game.values.values(), game.rules):
        have, left = game.turn_points + points, len(game.active) - len(keep) or 6
        bank, on = view.worth(have), view.roll(have, left)
        stop = bank is not None and bank >= on and (bank > 0 or game.final_by is None)
        choices.append((bank if stop else on, have, stop, keep))
    worth, _, stop, keep = max(choices, key=lambda c: c[:2])
    return worth, stop, keep


SAFE = 300                              # what easy is happy with


def _easy_plan(game):
    keep, points = best(game.values.values(), game.rules)
    have, left = game.turn_points + points, len(game.active) - len(keep) or 6
    target = game.leader_total - game.player.total if game.final_by is not None else 0
    return have, game.can_bank(have) and have >= target and (have >= SAFE or left < 4), keep


CARE = .85                              # medium trusts the next roll this much


def _medium_plan(game):
    """(what it is worth, whether to bank, faces to keep) for the best ordinary move."""
    player = game.player
    target = game.leader_total - player.total if game.final_by is not None else 0
    choices = []
    for keep, points in options(game.values.values(), game.rules):
        have = game.turn_points + points
        left = len(game.active) - len(keep) or 6
        chance, gain = odds(left, game.rules)
        roll_worth = CARE * chance * (have + gain)
        may_stop = game.can_bank(have) and have >= target
        stop = may_stop and (have >= roll_worth or player.total + have >= 10_000)
        choices.append((have if stop else roll_worth, stop, keep))
    return max(choices, key=lambda c: c[0])


PLANS = {"easy": _easy_plan, "medium": _medium_plan, "hard": _hard_plan}


def wants_straight(game):
    """Whether re-rolling one die for a straight beats every ordinary move."""
    level = game.rules.level
    if game.straight_chance() is None or level == "easy":
        return False
    have = game.turn_points + 1500
    if level == "hard":
        return _view(game).best(have, 6) / 6 > _hard_plan(game)[0]
    chance, gain = odds(6, game.rules)
    return CARE * max(have, CARE * chance * (have + gain)) / 6 > _medium_plan(game)[0]


def decide(game):
    """Returns (dice to keep, whether to bank afterwards)."""
    _, stop, keep = PLANS[game.rules.level](game)
    wanted, dice = Counter(keep), []
    for die, face in game.values.items():
        if wanted[face]:
            wanted[face] -= 1
            dice.append(die)
    return dice, stop
