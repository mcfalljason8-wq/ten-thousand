"""Turn engine for 10,000. No graphics in here."""
import random
from dataclasses import dataclass, field

from .rules import WINNING_SCORE, best, score

READY, CHOOSE, BUST, OVER = "ready", "choose", "bust", "over"
DICE = range(6)


@dataclass
class Player:
    name: str
    cpu: bool = False
    total: int = 0
    history: list = field(default_factory=list)   # running total per turn, None for a bust
    lost: dict = field(default_factory=dict)      # place in history -> points that bust cost


class Game:
    def __init__(self, players, rules, rng=None):
        self.players = players
        self.rules = rules
        self.rng = rng or random.SystemRandom()
        self.current = 0
        self.final_by = None      # player who first reached 10,000
        self._begin_turn()

    # -- who goes first ----------------------------------------------------
    def roll_off(self, contenders, thrown=()):
        """One die each; thrown: {player: die} for who threw theirs already.
        Returns ({player: die}, players tied for highest)."""
        rolls = {i: thrown[i] if i in thrown else self.rng.randint(1, 6) for i in contenders}
        top = max(rolls.values())
        return rolls, [i for i in contenders if rolls[i] == top]

    def set_first(self, index):
        self.current = index
        self._begin_turn()

    # -- a turn ------------------------------------------------------------
    @property
    def player(self):
        return self.players[self.current]

    def _begin_turn(self):
        self.turn_points = 0
        self.turn_rolls = 0
        self.turn_hots = 0        # times all six scored this turn
        self.active = list(DICE)  # dice still to be rolled
        self.values = {}          # die -> face for the throw on the table
        self.hot = False          # all six just scored
        self.phase = READY

    def roll(self):
        if self.phase != READY:
            raise ValueError("cannot roll now")
        self.hot = False
        self.turn_rolls += 1
        self.values = {d: self.rng.randint(1, 6) for d in self.active}
        self.phase = CHOOSE if best(self.values.values(), self.rules)[1] else BUST
        return self.values

    def straight_chance(self):
        """(the two dice that match, the face needed) when the throw is one die
        off a full straight and the house rule is on, else None."""
        faces = set(self.values.values())
        if not (self.phase == CHOOSE and self.rules.on("chase_straight")
                and len(self.values) == 6 and len(faces) == 5):
            return None
        rolled = list(self.values.values())
        twins = [d for d, f in self.values.items() if rolled.count(f) == 2]
        return twins, (set(range(1, 7)) - faces).pop()

    def chase_straight(self):
        """Re-roll one of the matching dice. Anything but the missing face busts."""
        chance = self.straight_chance()
        if chance is None:
            raise ValueError("not one die off a straight")
        (_, die), needed = chance
        self.values[die] = self.rng.randint(1, 6)
        if self.values[die] != needed:
            self.phase = BUST
        return die

    def score_of(self, dice):
        return score([self.values[d] for d in dice], self.rules)

    def keep(self, dice):
        """Set scoring dice aside, adding them to the turn."""
        dice = set(dice)
        if self.phase != CHOOSE or not dice <= set(self.active):
            raise ValueError("cannot keep those dice now")
        found = self.score_of(dice)
        if found is None:
            raise ValueError("every die kept must score")
        self.turn_points += found.points
        self.active = [d for d in self.active if d not in dice]
        if not self.active:
            self.hot = True
            self.turn_hots += 1
            self.active = list(DICE)
        self.phase = READY
        return found

    def on_board(self, player):
        return player.total > 0 or not self.rules.opening_min

    def can_bank(self, points):
        return points > 0 and (self.on_board(self.player) or points >= self.rules.opening_min)

    def bank(self):
        if self.phase != READY or not self.can_bank(self.turn_points):
            raise ValueError("cannot bank now")
        p = self.player
        p.total += self.turn_points
        p.history.append(p.total)
        if self.final_by is None and p.total >= WINNING_SCORE:
            self.final_by = self.current
        self._advance()

    def end_bust(self):
        if self.phase != BUST:
            raise ValueError("not a bust")
        self.player.lost[len(self.player.history)] = self.turn_points
        self.player.history.append(None)
        self._advance()

    def _advance(self):
        self.current = (self.current + 1) % len(self.players)
        self._begin_turn()
        if self.current == self.final_by:
            self.phase = OVER

    @property
    def leader_total(self):
        return max(p.total for p in self.players)

    @property
    def winners(self):
        return [p for p in self.players if p.total == self.leader_total]
