"""The rules of Dominoes, and the computers that play it."""
import random

import pytest

from tenthousand import domino as D
from tenthousand import domino_ai as AI


def t(a, b):
    return D.TILES.index((min(a, b), max(a, b)))


def game(kind, hands, yard=(), current=0, **more):
    """A game with these tiles, where the first player starts."""
    g = D.Dominoes([f"P{i}" for i in range(len(hands))], kind=kind, rng=random.Random(1), **more)
    g.hands = [[t(*x) for x in hand] for hand in hands]
    g.yard, g.current, g.starter = [t(*x) for x in yard], current, current
    g.opener = max((x for x in g.hands[current] if D.is_double(x)), default=None)
    return g


def everything(g):
    return sorted([x[0] for x in (*g.line, *g.up, *g.down)] + g.yard + [x for h in g.hands for x in h])


@pytest.mark.parametrize("kind, sizes", [("block", {2: 8, 3: 6, 4: 6, 5: 5}), ("draw", {2: 7, 3: 5, 4: 4, 5: 3}),
                                         ("cross", {2: 7, 3: 5, 4: 4, 5: 3}), ("fives", {2: 5, 3: 5, 4: 5}), ("threes", {2: 5, 3: 5, 4: 5})])
def test_the_deal(kind, sizes):
    for n, each in sizes.items():
        for seed in range(30):
            g = D.Dominoes("abcde"[:n], kind=kind, rng=random.Random(seed))
            assert [len(h) for h in g.hands] == [each] * n and everything(g) == list(range(28))
            doubles = [x for h in g.hands for x in h if D.is_double(x)]
            assert g.opener == max(doubles) and g.opener in g.hands[g.current]
    with pytest.raises(ValueError):
        D.Dominoes("abcdef"[:max(sizes) + 1], kind=kind)


def test_the_double_has_to_start_but_not_in_all_fives():
    hands = [[(5, 5), (5, 0)], [(1, 1), (0, 0)]]
    g = game("draw", hands)
    assert g.play(t(0, 5), D.RIGHT) is None and g.moves() == [(t(5, 5), D.RIGHT)]
    g = game("fives", hands)
    assert g.play(t(0, 5), D.RIGHT) == 5


def test_matching_and_turns():
    g = game("block", [[(6, 6), (6, 2), (3, 3)], [(6, 5), (1, 1), (0, 0)]])
    assert g.play(t(3, 3), D.RIGHT) is None and g.play(t(6, 6), D.RIGHT) == 0
    assert g.current == 1 and g.play(t(1, 1), D.LEFT) is None and g.play(t(6, 5), D.LEFT) == 0
    assert g.ends == {D.LEFT: 5, D.RIGHT: 6} and g.count == 17
    assert g.play(t(6, 2), D.LEFT) is None and g.play(t(6, 2), D.RIGHT) == 0
    assert g.ends == {D.LEFT: 5, D.RIGHT: 2}


def test_knocking_in_block():
    g = game("block", [[(6, 6), (6, 2), (2, 1)], [(5, 4), (1, 1)]], yard=[(6, 0)])
    assert not g.knock()
    g.play(t(6, 6), D.RIGHT)
    assert not g.can_draw and g.draw() is None and g.can_knock and g.knock()
    assert g.current == 0 and g.lacks[1] == {6}


def test_drawing_until_something_fits():
    g = game("draw", [[(6, 6), (3, 3)], [(5, 4), (1, 1)]], yard=[(6, 0), (2, 2)])
    assert not g.can_draw
    g.play(t(6, 6), D.RIGHT)
    assert g.can_draw and not g.knock()
    assert g.draw() == t(2, 2) and g.current == 1 and g.can_draw
    assert g.draw() == t(6, 0) and not g.can_draw and g.draw() is None and g.lacks[1] == {6}
    assert g.play(t(6, 0), D.LEFT) == 0 and not g.yard


def test_the_last_two_stay_in_all_fives():
    g = game("fives", [[(6, 6), (3, 3), (2, 2)], [(5, 4), (1, 1)]], yard=[(6, 0), (0, 0), (2, 1)])
    g.play(t(6, 6), D.RIGHT)
    assert g.can_draw and g.draw() == t(2, 1)
    assert not g.can_draw and g.can_knock and len(g.yard) == 2


def test_what_counts_in_all_fives():
    g = game("fives", [[(5, 5), (5, 1), (5, 4), (1, 1), (6, 2)], [(5, 0), (0, 0), (5, 3), (4, 4), (6, 1)]])
    assert g.play(t(5, 5), D.RIGHT) == 10 and g.spinner == t(5, 5)      # a double counts in full
    assert g.ends == {D.LEFT: 5, D.RIGHT: 5}
    assert g.play(t(5, 0), D.LEFT) == 10 and set(g.ends) == {D.LEFT, D.RIGHT}
    assert g.play(t(5, 4), D.RIGHT) == 0 and g.count == 4              # the double is covered now
    assert g.ends == {D.LEFT: 0, D.RIGHT: 4, D.UP: 5, D.DOWN: 5}       # and its other sides are open
    assert g.play(t(5, 3), D.UP) == 0 and g.count == 7
    assert g.play(t(5, 1), D.DOWN) == 0 and g.count == 8
    assert g.play(t(0, 0), D.LEFT) == 0 and g.count == 8
    assert g.play(t(1, 1), D.DOWN) == 0 and g.count == 9
    assert g.play(t(4, 4), D.RIGHT) == 0 and g.count == 13
    assert g.totals == [10, 10]


def test_the_first_double_opens_later_too_but_only_that_one():
    g = game("fives", [[(6, 4), (4, 1), (1, 1)], [(4, 4), (1, 2), (6, 6)]])
    assert g.play(t(6, 4), D.RIGHT) == 10
    assert g.play(t(4, 4), D.LEFT) == 0 and g.count == 14 and set(g.ends) == {D.LEFT, D.RIGHT}
    g.play(t(4, 1), D.LEFT)
    assert g.ends == {D.LEFT: 1, D.RIGHT: 6, D.UP: 4, D.DOWN: 4}
    g.play(t(6, 6), D.RIGHT)
    g.play(t(1, 1), D.LEFT)
    assert g.phase == D.OVER and g.spinner == t(4, 4)


def test_fives_and_threes():
    g = game("threes", [[(6, 3), (1, 1), (0, 0)], [(6, 0), (3, 3), (5, 5)]])
    assert g.play(t(6, 3), D.RIGHT) == 9
    assert g.play(t(6, 0), D.RIGHT) == 3
    assert [g.points_for(n) for n in (0, 4, 5, 6, 7, 10, 15)] == [0, 0, 5, 6, 0, 10, 15]


def test_cross():
    g = game("cross", [[(6, 6), (6, 2), (6, 4), (2, 2)], [(6, 5), (6, 1), (5, 5), (4, 3)]], yard=[(0, 0)])
    g.play(t(6, 6), D.RIGHT)
    assert set(g.ends) == set(D.SIDES)
    g.play(t(6, 5), D.LEFT)
    assert set(g.ends) == {D.RIGHT, D.UP, D.DOWN} and set(g.ends.values()) == {6}
    g.play(t(6, 2), D.UP)
    assert g.play(t(5, 5), D.LEFT) is None                              # not before the cross is there
    g.play(t(6, 1), D.RIGHT)
    assert g.crossing and g.play(t(2, 2), D.UP) is None
    g.play(t(6, 4), D.DOWN)
    assert not g.crossing and g.ends == {D.LEFT: 5, D.RIGHT: 1, D.UP: 2, D.DOWN: 4}
    assert g.play(t(4, 3), D.DOWN) == 0


def test_going_out():
    for kind, points in (("draw", 14), ("fives", 15)):                  # 8 + 6, rounded each: 10 + 5
        g = game(kind, [[(4, 2)], [(4, 4)], [(6, 0)]], yard=[(0, 0), (1, 1), (2, 2)])
        g.line, g.last = [[t(4, 3), 4, 3]], t(4, 3)
        g.play(t(4, 2), D.LEFT)
        assert g.phase == D.OVER and g.out == 0 and not g.blocked and g.gain == [points, 0, 0]


def test_rounding_as_in_the_rules():
    assert [D.to_five(n) for n in (8, 3, 2, 0, 5, 7, 12, 18)] == [10, 5, 0, 0, 5, 5, 10, 20]
    for kind, points in (("block", 19), ("fives", 15), ("threes", 13)):
        g = game(kind, [[(3, 0), (6, 6)], [(5, 5), (1, 0)], [(3, 3)], [(4, 1)]])
        g.opener = t(6, 6)
        g.line, g.last, g.hands[0] = [[t(6, 6), 6, 6]], t(6, 6), [t(3, 0)]
        g.advance()
        assert g.phase == D.OVER and g.blocked and g.best == 0 and g.out is None
        assert g.gain == [points, 0, 0, 0]                              # 3 against 11, 6 and 5


def test_a_tie_in_a_blocked_hand():
    g = game("block", [[(4, 0), (1, 1)], [(3, 1), (2, 0)]])
    g.line, g.last = [[t(6, 6), 6, 6]], t(6, 6)
    g.advance()
    assert g.best == 0 or D.pips(min(g.hands[1], key=D.pips)) == 2
    assert g.gain == [0, 0] and not g.winners


def test_partners():
    g = game("fives", [[(5, 5)], [(6, 3)], [(6, 6)], [(1, 0)]], partners=True)
    g.play(t(5, 5), D.RIGHT)                                            # 10 in play; the others hold 9 + 1
    assert g.out == 0 and g.totals == [20, 0, 20, 0] and g.rounds == [[[10, 10], [0, 0], [10, 10], [0, 0]]]
    assert not D.Dominoes("abc", kind="fives", partners=True).partners
    g = D.Dominoes("abcd", 10, "fives", True, rng=random.Random(2))
    g.score(3, 15)
    assert g.winners == [1, 3] and g.phase == D.OVER


def test_the_first_to_get_there_wins_at_once():
    g = game("fives", [[(5, 5), (6, 5)], [(5, 0), (1, 1)]], target=20)
    g.totals = [5, 15]
    g.play(t(5, 5), D.RIGHT)
    assert g.phase == D.PLAY and g.totals == [15, 15]
    g.play(t(5, 0), D.RIGHT)
    assert g.phase == D.OVER and g.winners == [1] and g.out is None and len(g.rounds) == 1


def test_muggins():
    hands = [[(5, 5), (6, 5), (2, 2)], [(5, 0), (1, 1), (3, 3)], [(5, 1), (4, 4), (0, 0)]]
    g = game("fives", hands, muggins=True)
    assert g.play(t(5, 5), D.RIGHT) == 10 and g.totals == [0, 0, 0]
    assert g.call(1) is None                                            # still too early for the others
    assert g.call(0) == [0, 10] and g.call(0) is None and g.totals == [10, 0, 0]
    assert g.play(t(5, 0), D.LEFT) == 10
    g.play(t(5, 1), D.RIGHT)
    assert g.call(1) is None                                            # and now too late for whoever forgot
    assert g.call(2) == [1, 10] and g.call(0) is None and g.totals == [10, 0, 10]
    assert not D.Dominoes("ab", kind="draw", muggins=True).muggins
    g = game("fives", [[(5, 5)], [(1, 1)]], muggins=True)
    g.play(t(5, 5), D.RIGHT)                                            # nobody plays after the last tile
    assert g.totals[0] == 10 + 0 and g.phase == D.OVER


@pytest.mark.parametrize("kind", list(D.KINDS))
@pytest.mark.parametrize("level", list(AI.LEVELS))
def test_whole_games(kind, level):
    rng = random.Random(f"{kind}{level}")
    for n in D.KINDS[kind].tiles:
        g = D.Dominoes("abcde"[:n], 60, kind, n == 4, rng.random() < .5, rng)
        for _ in range(3000):
            if g.phase == D.OVER:
                if g.winners:
                    break
                g.deal()
            before = [sorted(h) for h in g.hands], list(g.yard), g.count, g.ends
            move = AI.choose(g, rng, AI.LEVELS[level])
            assert before == ([sorted(h) for h in g.hands], g.yard, g.count, g.ends)
            p = g.current
            if move:
                assert g.play(*move) is not None
                g.call(p)
            else:
                assert g.can_draw != g.can_knock
                assert g.draw() is not None if g.can_draw else g.knock()
            assert everything(g) == list(range(28))
        assert g.winners and max(g.totals) >= 60


class Closed(list):
    """Tiles nobody may look at; counting them is fine."""
    def __iter__(self):
        raise AssertionError("looked at hidden tiles")
    __getitem__ = __contains__ = __iter__


@pytest.mark.parametrize("level", list(AI.LEVELS))
def test_the_computers_never_peek(level):
    rng = random.Random(5)
    for kind in D.KINDS:
        g = D.Dominoes("abcd", 100, kind, True, rng=rng)
        for _ in range(60):
            if g.phase == D.OVER:
                break
            hands, yard, me = g.hands, g.yard, g.current
            g.hands, g.yard = [h if p == me else Closed(h) for p, h in enumerate(hands)], Closed(yard)
            move = AI.choose(g, rng, AI.LEVELS[level])
            g.hands, g.yard = hands, yard
            g.play(*move) if move else g.draw() if g.can_draw else g.knock()


def test_what_the_others_lack_is_true():
    rng = random.Random(8)
    for kind in ("draw", "block", "fives"):
        for _ in range(40):
            g = D.Dominoes("abc", 100, kind, rng=rng)
            while g.phase == D.PLAY:
                move = AI.choose(g, rng, AI.EASY)
                drew = not move and g.can_draw
                g.play(*move) if move else g.draw() if drew else g.knock()
                for p, lacks in enumerate(g.lacks):
                    if not (drew and p == g.current):       # the tile just drawn may fit
                        assert g.phase == D.OVER or not lacks & {n for x in g.hands[p] for n in D.TILES[x]}, (kind, p)
