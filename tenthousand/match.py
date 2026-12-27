"""A game as the server sees it: the same moves as the table on screen, without the screen."""
import random

from . import ai
from .game import BUST, CHOOSE, OVER, READY, Game, Player
from .net import Feed

MOVES = ("rolloff", "roll", "keep", "bank", "chase")


class Match:
    def __init__(self, names, rules, rng=None):
        self.game = Game([Player(name) for name in names], rules, Feed())
        self.dice = rng or random.SystemRandom()
        self.contenders = list(range(len(names)))
        self.step = 0

    @property
    def seat(self):
        """Whose turn it is. None before the first turn and after the last."""
        return None if len(self.contenders) > 1 or self.over else self.game.current

    @property
    def over(self):
        return self.game.phase == OVER

    def allowed(self, move, dice):
        game = self.game
        if move == "rolloff":
            return len(self.contenders) > 1
        if self.seat is None:
            return False
        if move == "roll":
            return game.phase == READY
        if game.phase != CHOOSE or move not in MOVES:
            return False
        if move == "chase":
            return game.straight_chance() is not None
        if len(set(dice)) != len(dice) or not set(dice) <= set(game.active):
            return False
        found = game.score_of(dice)
        return bool(found) and (move == "keep" or game.can_bank(game.turn_points + found.points))

    def make(self, move, dice=()):
        """Carry out an allowed move. Returns (dice rolled, whether it was a bust)."""
        game = self.game
        count = {"rolloff": len(self.contenders), "roll": len(game.active), "bank": 0, "chase": 1,
                 "keep": len(game.active) - len(dice) or 6}[move]
        rolls = [self.dice.randint(1, 6) for _ in range(count)]
        game.rng.rolls.extend(rolls)
        self.step += 1
        if move == "rolloff":
            _, self.contenders = game.roll_off(self.contenders)
            if len(self.contenders) == 1:
                game.set_first(self.contenders[0])
        elif move == "chase":
            game.chase_straight()
        else:
            if move in ("keep", "bank"):
                game.keep(dice)
            game.bank() if move == "bank" else game.roll()
        bust = game.phase == BUST
        if bust:
            game.end_bust()
        return rolls, bust

    def idea(self):
        """What a computer player would do now: (move, dice)."""
        if self.game.phase == READY:
            return "roll", []
        if ai.wants_straight(self.game):
            return "chase", []
        dice, stop = ai.decide(self.game)
        return "bank" if stop else "keep", sorted(dice)
