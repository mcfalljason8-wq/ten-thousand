"""How the computer plays Texas Hold 'Em. It looks only at what a person in its seat could see: its own
two cards, the board, the chips, and who bet how much. It imagines many ways the hidden cards could be."""
import random
from dataclasses import dataclass

from .holdem import CALL, CHECK, FOLD, PRE, RAISE, height, strength


@dataclass(frozen=True)
class Level:
    name: str
    tries: int                  # how many ways it imagines the hidden cards
    blur: float                 # how far its judgement may be off
    loose: float                # how much too gladly it calls
    fear: float                 # how much it reads out of the bets of others
    nerve: float                # how often it bets with little in its hand
    drive: float                # how often it bets when it is ahead


EASY = Level("Easy", 60, .13, .10, 0, .05, .45)
MEDIUM = Level("Medium", 120, .05, .02, .45, .07, .75)
HARD = Level("Hard", 220, 0, -.01, 1.0, .12, .92)
LEVELS = {"easy": EASY, "medium": MEDIUM, "hard": HARD}


def start_value(a, b):
    """How good two cards are to begin with, about 0 to 1 (Bill Chen's way of counting)."""
    x, y = sorted((height(a), height(b)), reverse=True)
    points = {14: 10, 13: 8, 12: 7, 11: 6}.get(x, x / 2)
    if x == y:
        points = max(5, 2 * points)
    else:
        gap = x - y - 1
        points += (2 if a // 13 == b // 13 else 0) - (0, 1, 2, 4)[gap] if gap < 4 else (2 if a // 13 == b // 13 else 0) - 5
        if gap < 2 and x < 12:
            points += 1
    return max(0.0, min(1.0, (points + 1) / 21))


def likely(game, p, level):
    """How good the cards of p probably were to begin with, from what they did: the least start_value."""
    if not level.fear:
        return 0.0
    paid = game.put[p] / max(1, game.big)
    seen = .13 * min(3, game.raises[p]) + (.10 if paid > 1 else 0) + (.10 if paid > 6 else 0)
    return min(.42, level.fear * seen)


def chance(game, me, level, rng):
    """The share of the pot these cards win on average, if everyone stays to the end."""
    mine, others = game.hands[me], [p for p in game.live if p != me]
    known = {*mine, *game.board}
    deck = [c for c in range(52) if c not in known]
    wants = [likely(game, p, level) for p in others]
    need, got = 5 - len(game.board), 0.0
    for _ in range(level.tries):
        cards = rng.sample(deck, need + 2 * len(others) + 12)
        board, spare = game.board + cards[:need], cards[need:]
        my, share = strength(mine + board), 1
        for want in wants:
            pair = spare[:2]
            for k in range(2, min(9, len(spare) - 2 * len(others)), 2):     # rather cards that fit how they bet
                if start_value(*pair) >= want:
                    break
                spare[:2], spare[k:k + 2] = spare[k:k + 2], spare[:2]
                pair = spare[:2]
            spare = spare[2:]
            theirs = strength(pair + board)
            if theirs > my:
                share = 0
                break
            share += theirs == my
        got += 1 / share if share else 0
    return got / level.tries


def tidy(chips, game):
    """A bet as a person would make it: in steps of half a small blind."""
    step = max(1, game.small // 2)
    return int(round(chips / step)) * step


def choose(game, rng=None, level=EASY):
    """(what to do, what to raise to) for whoever is to act."""
    rng = rng or random
    me, call, pot = game.current, game.to_call, game.pot
    rivals = len(game.live) - 1
    p = chance(game, me, level, rng) + rng.uniform(-level.blur, level.blur)
    fair = 1 / (rivals + 1)                     # what an average hand wins
    price = call / (pot + call) if call else 0
    least, most = game.raise_range if game.can_raise else (0, 0)
    deep = game.stacks[me] / max(1, game.big)

    def to(share):
        """Raise by this share of the pot, or everything if little would be left."""
        want = game.high + tidy(max(game.step, share * (pot + call)), game)
        want = max(least, min(most, want))
        return RAISE, most if want > .7 * most else want

    before = game.phase == PRE
    edge = p / fair                             # 1 is average
    strong = (1.35 if before else 1.45) + .12 * game.raises[me] + (.25 if call > pot * .4 else 0)
    if game.can_raise:
        if before and deep < 9 and edge > 1.22 and level is not EASY:       # few chips left: all or nothing
            return RAISE, most
        if (edge > strong or p > .8) and rng.random() < level.drive:
            size = rng.uniform(.5, .8) if p < .85 else rng.uniform(.6, 1.1)
            if before:
                size = rng.uniform(.7, 1.0)
            if level is EASY:
                size *= .7
            return to(size)
        # A bluff now and then: against few, and rather when nobody has shown strength.
        calm = not call or call <= game.big and before
        if calm and rivals <= 2 and rng.random() < level.nerve * (1.5 if game.current == game.button else 1) and deep > 6:
            return to(rng.uniform(.45, .7))
    if not call:
        return CHECK, 0
    margin = .03 if game.phase != PRE and call > pot * .5 else 0
    if call >= game.stacks[me] and call > 3 * game.big:     # for everything one wants to be surer
        margin += .03
    if p + level.loose * (1 if call < game.stacks[me] / 2 else .5) >= price * (1.12 if before else 1.0) + margin:
        return CALL, 0
    return FOLD, 0
