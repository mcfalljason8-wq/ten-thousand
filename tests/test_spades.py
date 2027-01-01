"""The rules of Spades, and the computers that play it."""
import random

import pytest

from tenthousand import spades as S
from tenthousand import spades_ai as AI

RANKS = {"A": 0, "J": 10, "Q": 11, "K": 12, "10": 9, **{str(n): n - 1 for n in range(2, 10)}}


def c(text):
    """'AS' is the ace of spades, 'B' and 'L' are the jokers."""
    return {"B": S.BIG, "L": S.LITTLE}.get(text) if len(text) == 1 else "SHCD".index(text[-1]) * 13 + RANKS[text[:-1]]


def cards(text):
    return [c(t) for t in text.split()]


def game(**more):
    return S.Spades(["Ann", "Ben", "Cat", "Dan"], rng=random.Random(4), **more)


def played(g, bids, won, blind=()):
    """The hand as if it had gone like that."""
    g.bids, g.won, g.blind = list(bids), list(won), [p in blind for p in range(4)]
    g.count()
    return g.rounds[-1]


def test_the_deal():
    for jokers in (False, True):
        g = game(jokers=jokers)
        assert [len(h) for h in g.hands] == [13] * 4 and sorted(sum(g.hands, [])) == S.pack(jokers)
        assert (S.BIG in S.pack(jokers)) is jokers and (c("2H") in S.pack(jokers)) is not jokers and (c("2C") in S.pack(jokers)) is not jokers
        assert c("2D") in S.pack(jokers) and c("2S") in S.pack(jokers)
    assert g.dealer == 0 and g.current == 1, "left of the dealer begins"
    g.deal()
    assert g.dealer == 1 and g.current == 2
    with pytest.raises(ValueError):
        S.Spades(["Ann", "Ben"])


def test_everyone_bids_once():
    g = game()
    assert not g.bid(14) and not g.bid(-1) and not g.bid("3") and not g.bid(True) and g.play(g.hands[1][0]) is None
    for p, n in ((1, 3), (2, 0), (3, 13), (0, 4)):
        assert g.current == p and g.phase == S.BID and g.bid(n)
    assert g.phase == S.PLAY and g.current == 1 and g.contract(0) == 4 and g.contract(1) == 16 and not g.bid(2)


def test_blind_nil_is_for_those_a_hundred_behind():
    g = game()
    assert all(g.looked) and not g.bid(0, True)
    g.totals = [150, 51]
    g.deal()
    assert all(g.looked), "99 is not enough"
    g.totals = [150, 50]
    g.deal()
    assert g.looked == [True, False, True, False] and g.current == 3
    assert not g.bid(3), "not before looking"
    assert not g.bid(2, True) and g.look(3) and not g.look(3) and not g.bid(0, True) and g.bid(0)
    assert g.bid(3) and g.current == 1 and g.bid(0, True) and g.blind == [False, True, False, False] and g.looked[1]


def test_what_may_be_played():
    g = game()
    g.phase, g.bids, g.current = S.PLAY, [3] * 4, 0
    g.hands = [cards("AS 3H 4D"), cards("2S 5H 6H"), cards("7S KC"), cards("9H 9S")]
    assert g.legal() == cards("3H 4D") and g.play(c("AS")) is None, "spades are not broken"
    assert g.play(c("3H")) == -1 and g.legal() == cards("5H 6H") and g.play(c("2S")) is None
    assert g.play(c("5H")) == -1 and g.legal() == cards("7S KC") and not g.broken
    assert g.play(c("7S")) == -1 and g.broken and g.play(c("9H")) == 2, "the spade takes it"
    assert g.won == [0, 0, 1, 0] and g.current == 2 and not g.trick
    g.current = 0
    assert g.legal() == cards("AS 4D")
    g.broken, g.hands[0] = False, cards("AS 4S")
    assert g.legal() == cards("AS 4S"), "nothing else left"


def test_who_takes_the_trick():
    def taker(text):
        return S.best(list(enumerate(cards(text))))[0]
    assert taker("5H KH AD 2H") == 1 and taker("5H AH 2S KH") == 2 and taker("5H 3S 2S KH") == 1
    assert taker("KS AS L B") == 3 and taker("AD L 2S AS") == 1


def test_jokers_are_spades():
    g = game(jokers=True)
    g.phase, g.bids, g.current = S.PLAY, [3] * 4, 0
    g.hands = [cards("B 3H"), cards("L 5H"), cards("4S AH"), cards("6H 6D")]
    assert g.legal() == cards("3H")
    g.broken = True
    assert g.play(c("B")) == -1 and g.legal() == cards("L"), "it follows a spade"


def test_scores():
    a, b = played(game(), (4, 3, 3, 3), (5, 2, 3, 3))
    assert (a["points"], a["bags"], a["score"]) == (71, 1, 71) and (b["points"], b["score"]) == (-60, -60)
    a, b = played(game(), (0, 3, 4, 5), (0, 5, 5, 3))
    assert a["nils"] == [(0, 100)] and a["score"] == 141 and b["score"] == 80
    a, _ = played(game(), (0, 3, 4, 5), (2, 4, 3, 4))
    assert a["nils"] == [(0, -100)] and a["points"] == 41 and a["score"] == -59, "its tricks count for the partner"
    a, b = played(game(), (0, 0, 4, 5), (0, 1, 4, 8), blind=(0, 1))
    assert a["score"] == 240 and b["nils"] == [(1, -200)] and b["score"] == 54 - 200
    a, _ = played(game(), (0, 6, 0, 6), (1, 6, 2, 4))
    assert a["points"] == 3 and a["score"] == 3 - 200


def test_ten_bags_cost_a_hundred():
    g = game()
    g.bags, g.totals = [8, 9], [200, 200]
    a, b = played(g, (2, 3, 2, 2), (4, 3, 3, 3))
    assert a["bags"] == 3 and a["fine"] == 100 and a["score"] == 43 - 100 and g.bags[0] == 1
    assert b["bags"] == 1 and b["score"] == 51 - 100 and g.bags == [1, 0] and g.totals == [143, 151]


def test_the_end():
    g = game()
    g.totals = [450, 460]
    played(g, (3, 3, 3, 3), (3, 4, 3, 3))
    assert g.totals == [510, 521] and g.winner == 1 and g.winners == [1, 3]
    g = game()
    g.totals = [450, 450]
    played(g, (3, 3, 3, 3), (3, 3, 3, 3))
    assert g.totals == [510, 510] and g.winner is None and not g.winners, "another hand decides"


@pytest.mark.parametrize("jokers", (False, True))
def test_computers_play_whole_games(jokers):
    rng = random.Random(9)
    for levels in (("easy", "hard"), ("medium", "medium")):
        g = game(jokers=jokers, target=300)
        lv = [AI.LEVELS[name] for name in levels * 2]
        while g.winner is None:
            assert len(g.rounds) < 150
            g.deal() if g.phase == S.OVER else None
            while g.phase != S.OVER:
                me = g.current
                if g.phase == S.BID:
                    if g.may_blind(me) and AI.blind(g, lv[me], rng):
                        assert g.bid(0, True)
                    else:
                        g.look(me)
                        assert g.bid(AI.choose_bid(g, rng, lv[me]))
                else:
                    assert g.play(AI.choose(g, rng, lv[me])) is not None
            assert sum(g.won) == 13 and not any(g.hands)
        assert g.totals[g.winner] >= 300


@pytest.mark.parametrize("level", AI.LEVELS)
def test_computers_do_not_look_at_hidden_cards(level):
    """Whatever the others hold, a computer does the same."""
    rng, lv = random.Random(2), AI.LEVELS[level]
    for deal in range(12):
        g = S.Spades(list("abcd"), jokers=deal % 2 == 1, rng=rng)
        g.totals = [rng.choice((0, 420)), 420]
        g.deal()
        while g.phase != S.OVER:
            me, seed = g.current, rng.random()
            hands = [list(h) for h in g.hands]

            def decide():
                own = random.Random(seed)
                return (AI.blind(g, lv, own), AI.choose_bid(g, own, lv)) if g.phase == S.BID else AI.choose(g, own, lv)
            first = decide()
            hidden = [x for p in range(4) if p != me for x in hands[p]]
            rng.shuffle(hidden)
            for p in range(4):
                if p != me:
                    g.hands[p] = [hidden.pop() for _ in hands[p]]
            assert decide() == first
            g.hands = [[None] * len(h) if p != me else h for p, h in enumerate(hands)]
            assert decide() == first
            g.hands = hands
            if g.phase == S.BID:
                g.look(me)
                assert g.bid(first[1])
            else:
                assert g.play(first) is not None


def test_sensible_bids():
    rng = random.Random(1)
    g = game()

    def bid(text, level=AI.HARD):
        g.hands[g.current] = cards(text)
        return AI.choose_bid(g, rng, level)
    assert bid("2S 3S 4H 5H 2H 3C 4C 6C 7C 2D 3D 5D 8D") == 0
    assert bid("2S 3S 4H 5H 2H 3C 4C 6C 7C 2D 3D 5D 8D", AI.EASY) >= 1
    assert 7 <= bid("AS KS QS JS 10S 2S AH KH AC KC 4C AD 5D") <= 11
