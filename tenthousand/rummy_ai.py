"""How the computer plays Rummy. It looks only at what a person in its seat could see."""
import random

from .rummy import new_run, plays_with, rank, suit, value

SLIP = .07                      # how often it overlooks a card that could be played


def worth(game, cards, target):
    run = new_run(cards) if target is None else game.runs[target]
    if target is not None:
        run = type(run)(run.kind, run.with_cards(cards))
    return sum(run.points(c) for c in cards)


def plays(game, hand, must=None):
    """Every way to lay something down from this hand, the best first."""
    found = {(tuple(sorted(cards)), target) for card in ([must] if must is not None else hand)
             for cards, target in plays_with(card, hand, game.runs)}
    return sorted(found, key=lambda p: (-worth(game, *p), -len(p[0]), str(p)))


def layout(game, hand, must=None):
    """(points laid, cards left) after laying down what it can, one play after the other."""
    points, hand = 0, list(hand)
    while True:
        # Off the table's runs only as they are now; close enough to compare choices.
        found = plays(game, hand, must)
        if not found:
            return points, hand
        cards, target = found[0]
        points, must = points + worth(game, cards, target), None
        hand = [c for c in hand if c not in cards]


def hope(card, hand):
    """How well a card goes with others that are not laid down yet."""
    others = [c for c in hand if c != card]
    pairs = sum(rank(c) == rank(card) for c in others)
    near = sum(suit(c) == suit(card) and min(abs(rank(c) - rank(card)), 13 - abs(rank(c) - rank(card))) <= 2 for c in others)
    return 4 * pairs + 3 * near


def judge(points, left, danger):
    return points - danger * sum(map(value, left)) + .6 * sum(min(6, hope(c, left)) for c in left)


def choose_draw(game):
    """None for the deck, or the place in the path to pick up from."""
    if game.floating:
        return None
    hand = game.hand
    danger = .9 if min(len(h) for k, h in enumerate(game.hands) if k != game.current) <= 2 else .45
    best, choice = judge(*layout(game, hand), danger) + 3 * bool(game.deck), None     # a new card is worth a little
    for i in range(len(game.path)):
        if game.can_take(i):
            top = i == len(game.path) - 1
            score = judge(*layout(game, hand + game.path[i:], None if top else game.path[i]), danger)
            if score > best:
                best, choice = score, i
    return choice


def choose_play(game, rng=random):
    """(cards, target) to lay down next, or None to go on to the discard."""
    found = plays(game, game.hand, game.must)
    if not found:
        return None
    if game.must is None and not game.floating:
        if len(game.hand) == 1 and game.can_discard(game.hand[0]):
            return None                 # going out beats floating
        if len(found[0][0]) == 1 and found[0][1] is not None and rng.random() < SLIP:
            return None
    return found[0]


def choose_discard(game):
    hand = [c for c in game.hand if game.can_discard(c)]
    return min(hand, key=lambda c: (bool(game.fits(c)) and len(hand) > 1 and 30) + hope(c, game.hand) * 1.5 - value(c) * .6)
