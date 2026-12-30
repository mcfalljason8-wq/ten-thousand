"""Texas Hold 'Em without graphics: hands, blinds, betting, pots, and that computers do not peek."""
import random

import pytest

from tenthousand import holdem as H
from tenthousand import holdem_ai as AI

RANKS = "A23456789TJQK"


def c(text):
    """'Ah Td' as cards"""
    return [13 * "shcd".index(k[1]) + RANKS.index(k[0]) for k in text.split()]


def game(n=3, chips=1000, stacks=None, **more):
    g = H.Holdem([f"P{i}" for i in range(n)], chips, rng=random.Random(5), **more)
    if stacks:                                  # a new hand with these stacks
        g.stacks, g.button, g.hand_no = list(stacks), -1, 0
        g.deal()
    return g


def play(g, *moves):
    for m in moves:
        do, to = m if isinstance(m, tuple) else (m, 0)
        assert g.act(do, to) is not None, (m, g.phase, g.current)


def finish(g, board=None, hands=None):
    """Everyone checks to the end."""
    if hands:
        for p, h in hands.items():
            g.hands[p] = c(h)
    while g.phase != H.OVER:
        if g.current is None:
            g.go_on()
            if board and g.phase != H.OVER:
                g.board = c(board)[:len(g.board)]
        else:
            play(g, H.CALL if g.to_call else H.CHECK)


# -- what hands are worth ----------------------------------------------------------------
LADDER = [("Th Jh Qh Kh Ah", "Royal flush"), ("Th 9h 8h 7h 6h", "Straight flush, ten high"),
          ("5c 4c 3c 2c Ac", "Straight flush, five high"),
          ("As Ah Ac Ad 2s", "Four aces"), ("3s 3h 3c 3d Ks", "Four threes"),
          ("8s 8h 8c 4d 4s", "Full house, eights over fours"), ("Qc Tc 7c 6c 2c", "Flush, queen high"),
          ("As Kh Qc Jd Ts", "Straight, ace high"), ("9h 8c 7s 6d 5h", "Straight, nine high"), ("5h 4c 3s 2d Ah", "Straight, five high"),
          ("Js Jh Jc 7d 4s", "Three jacks"), ("Qs Qh 7c 7d 4s", "Two pair, queens and sevens"),
          ("Ts Th Kc 4d 3s", "Pair of tens"), ("As Jh 9c 4d 3s", "Ace high"), ("Ks Qh 9c 4d 3s", "King high")]


def test_the_order_of_hands():
    values = [H.strength(c(cards)) for cards, _ in LADDER]
    assert values == sorted(values, reverse=True) and len(set(values)) == len(values)
    assert [H.describe(v) for v in values] == [words for _, words in LADDER]


def test_the_best_five_of_seven():
    rng = random.Random(1)
    for _ in range(400):
        cards = rng.sample(range(52), 7)
        five = H.best_five(cards)
        assert H.strength(five) == H.strength(cards) and len(five) == 5
    # two threes, three pairs, a straight flush next to a higher flush card
    assert H.describe(H.strength(c("8s 8h 8c 4d 4s 4h Kc"))) == "Full house, eights over fours"
    assert H.strength(c("8s 8h 6c 6d 4s 4h Kc")) == (H.TWO_PAIR, 8, 6, 13)
    assert H.strength(c("9h 8h 7h 6h 5h Ah Kc")) == (H.STRAIGHT_FLUSH, 9)
    assert H.strength(c("Qs Kh Ac 2d 3s 9h 8c"))[0] == H.HIGH, "no straight around the corner"


def test_kickers_decide_and_only_five_cards_count():
    board = "Ah 9c 5d 4s 2h"
    assert H.strength(c("As Kd " + board)) > H.strength(c("Ac Qd " + board))
    board = "Ah Ac Kd Qs Jh"
    assert H.strength(c("2s 3d " + board)) == H.strength(c("4s 5d " + board))


# -- dealing ---------------------------------------------------------------------------------
def test_button_blinds_and_dealing():
    g = game(4)
    deck = list(range(52))
    random.Random(5).shuffle(deck)
    assert (g.button, g.sb, g.bb, g.current) == (0, 1, 2, 3)
    assert g.bets == [0, 10, 20, 0] and g.pot == 30
    top = deck[::-1]
    assert [g.hands[p] for p in (1, 2, 3, 0)] == [[top[k], top[k + 4]] for k in range(4)], "small blind first, button last"
    play(g, "call", "call", "call")
    assert g.current == g.bb and g.to_call == 0 and g.can_raise, "the big blind may still raise"
    play(g, "check")
    assert g.current is None and g.go_on() == H.FLOP
    assert g.burnt == [top[8]] and g.board == top[9:12] and g.current == 1, "after the flop the small blind begins"
    finish(g)
    assert len(g.burnt) == 3 and g.board == top[9:12] + [top[13], top[15]]
    g.deal()
    assert (g.button, g.sb, g.bb) == (1, 2, 3)


def test_two_players_the_button_is_the_small_blind():
    g = game(2)
    assert (g.button, g.sb, g.bb, g.current) == (0, 0, 1, 0)
    play(g, "call", "check")
    g.go_on()
    assert g.current == 1, "and acts last from the flop on"


def test_button_passes_over_who_is_out():
    g = game(4, stacks=[1000, 0, 1500, 1500])
    assert g.dealt == [0, 2, 3] and (g.button, g.sb, g.bb, g.current) == (0, 2, 3, 0)
    play(g, "fold", "fold")
    g.go_on()
    g.deal()
    assert g.button == 2


def test_blinds_rise_and_antes():
    g = game(3, rise=2, ante=True)
    assert g.put == [5, 15, 25] and g.bets == [0, 10, 20] and g.middle == 15
    for bigs in (20, 40, 40, 80):
        play(g, "fold", "fold")
        g.go_on()
        g.deal()
        assert g.big == bigs
    assert game(3, rise=0).until_rise == 0


# -- betting -----------------------------------------------------------------------------------
def test_what_is_allowed():
    g = game(3)
    assert g.act("check") is None and g.act("raise", 39) is None and g.act("raise", 1001) is None
    assert g.act("raise", 50.0) is None and g.act("dance") is None and g.current == 0
    assert g.raise_range == (40, 1000)
    play(g, ("raise", 70))
    assert g.raise_range == (120, 1000), "at least as much more as the last raise"
    play(g, ("raise", 200), "fold", "call")
    assert g.current is None and g.pot == 420 and g.act("check") is None
    g.go_on()
    assert g.raise_range == (20, 800) and g.act("call") is None


def test_everyone_else_folds():
    g = game(3)
    play(g, ("raise", 60), "fold", "fold")
    assert g.back == (0, 40), "nobody called that part"
    assert not g.showing and g.go_on() == H.OVER
    assert g.won == [50, 0, 0] and g.stacks == [1030, 990, 980] and not g.values, "without showing"


def test_short_all_in_does_not_open_the_betting_again():
    g = game(3, stacks=[1000, 1000, 130])
    play(g, ("raise", 100), "call", ("raise", 130))
    assert g.current == 0 and g.to_call == 30 and not g.can_raise and g.act("raise", 500) is None
    play(g, "call", "call")
    g = game(3, stacks=[1000, 1000, 200])
    play(g, ("raise", 100), "call", ("raise", 200))
    assert g.can_raise and g.raise_range[0] == 300, "a full raise does"


def test_all_in_runs_out_the_board():
    g = game(2)
    play(g, ("raise", 1000), "call")
    assert g.current is None and g.showing
    for phase in (H.FLOP, H.TURN, H.RIVER, H.OVER):
        assert g.go_on() == phase and g.current is None
    assert len(g.board) == 5 and sum(g.stacks) == 2000


def test_a_blind_that_is_too_short():
    g = game(2, stacks=[1000, 5])
    assert g.current is None, "the small blind already covers it"
    finish(g)
    assert sum(g.stacks) == 1005
    g = game(3, stacks=[1000, 1000, 5])
    assert g.current == 0 and g.to_call == 20 and g.raise_range[0] == 40, "the others still owe a whole big blind"


# -- pots -----------------------------------------------------------------------------------------
def test_side_pots():
    g = game(3, stacks=[300, 1000, 600])
    play(g, ("raise", 300), ("raise", 1000), "call")
    assert g.back == (1, 400) and g.pots() == [(900, [0, 1, 2]), (600, [1, 2])]
    finish(g, "2s 7h 9c Jd 3s", {0: "As Ah", 1: "Kc Kd", 2: "Qs Qh"})
    assert g.stacks == [900, 1000, 0] and g.results == [(900, [0]), (600, [1])]
    assert g.gone == {2: (1, 600)} and not g.winners


def test_ties_share_and_odd_chips():
    g = game(3, stacks=[1000, 1000, 1000])
    play(g, ("raise", 75), "fold", "call")
    finish(g, "As Kh Qc Jd Ts", {0: "2s 2h", 2: "3s 3h"})
    assert g.pot == 160 and g.won == [80, 0, 80]
    g = game(3, stacks=[1000, 1000, 1000])
    play(g, ("raise", 75), ("raise", 135), "call", "call")
    g.put[1] += 1                               # as if one odd chip were in there
    g.stacks[1] -= 1
    g.folded.add(1)
    finish(g, "As Kh Qc Jd Ts", {0: "2s 2h", 2: "3s 3h"})
    assert g.won == [203, 0, 203] or g.won[2] == g.won[0] + 0 and sum(g.won) == 406


def test_odd_chip_goes_left_of_the_button():
    g = game(3, chips=500)                      # blinds 5 and 10
    play(g, ("raise", 25), "fold", "call")
    assert g.pot == 55
    finish(g, "As Kh Qc Jd Ts", {0: "2s 2h", 2: "3s 3h"})
    assert g.won == [27, 0, 28]


def test_folded_chips_stay_in_the_pot():
    g = game(3, stacks=[1000, 1000, 100])
    play(g, ("raise", 300), "call", "call")
    assert g.pots() == [(300, [0, 1, 2]), (400, [0, 1])]
    g.go_on()
    play(g, ("raise", 200), "fold")             # the small blind bets, the button gives up
    assert g.back == (1, 200) and g.showing
    finish(g, "2s 7h 9c Jd 3s", {1: "Kc Kd", 2: "As Ah"})
    assert g.stacks == [700, 1100, 300]


def test_any_moves_keep_every_chip():
    """Thousands of hands of nonsense: no chip is lost, and every game ends."""
    rng = random.Random(3)
    for k in range(60):
        n = rng.randint(2, 6)
        g = H.Holdem([str(i) for i in range(n)], rng.choice(H.CHIPS), 5, bool(k % 2), rng)
        total = n * g.chips
        while not g.winners:
            if g.phase == H.OVER:
                assert sum(g.stacks) == total and sum(g.won) == sum(g.put) and min(g.stacks) >= 0
                assert sum(c for c, _ in g.results) == sum(g.put)
                g.deal()
            elif g.current is None:
                assert len({g.bets[p] for p in g.able}) <= 1 or len(g.live) < 2
                g.go_on()
            else:
                assert sum(g.stacks) + g.pot == total
                do = rng.choice(("fold", "check", "call", "call", "raise"))
                low, high = g.raise_range
                g.act(do, rng.choice((low, high, rng.randint(low, max(low, high)))))
            cards = g.deck + g.burnt + g.board + [c for h in g.hands for c in h]
            assert sorted(cards) == list(range(52))
        order = sorted(range(n), key=g.standing)
        assert order[-1] == g.winners[0] and len(g.gone) == n - 1


# -- the computers -----------------------------------------------------------------------------------
@pytest.mark.parametrize("level", AI.LEVELS.values(), ids=list(AI.LEVELS))
def test_computers_play_and_never_peek(level):
    for seed in range(12):
        g = game(4)
        g.rng = random.Random(seed)
        g.deal()
        for _ in range(40):
            if g.phase == H.OVER:
                break
            if g.current is None:
                g.go_on()
                continue
            move = AI.choose(g, random.Random(seed), level)
            real = [list(h) for h in g.hands], list(g.deck), list(g.burnt)
            hidden = [x for x in range(52) if x not in g.hands[g.current] and x not in g.board]
            random.Random(seed + 1).shuffle(hidden)
            g.hands = [h if p == g.current else [hidden.pop() for _ in h] for p, h in enumerate(g.hands)]
            g.deck, g.burnt = [], []
            assert AI.choose(g, random.Random(seed), level) == move
            g.hands, g.deck, g.burnt = real
            play(g, move)
        assert g.phase == H.OVER


def test_computers_know_good_cards_from_bad():
    assert AI.start_value(*c("As Ah")) > AI.start_value(*c("As Ks")) > AI.start_value(*c("Td 9d")) > AI.start_value(*c("7s 2h"))
    for level in (AI.MEDIUM, AI.HARD):
        folds = {}
        for hand in ("As Ah", "7s 2h"):
            folds[hand] = 0
            for seed in range(30):
                g = game(3)
                play(g, ("raise", 200))
                g.hands[g.current] = c(hand)
                folds[hand] += AI.choose(g, random.Random(seed), level)[0] == "fold"
        assert folds["As Ah"] == 0 and folds["7s 2h"] >= 28
