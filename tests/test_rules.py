import random
from dataclasses import replace

import pytest

from tenthousand import ai
from tenthousand.game import BUST, CHOOSE, OVER, READY, Game, Player
from tenthousand.rules import LEVELS, Rules, best, score

STD = Rules()
HOUSE = Rules(house=True)


def pts(dice, rules=STD):
    found = score([int(c) for c in dice], rules)
    return found.points if found else None


@pytest.mark.parametrize("dice,want", [
    ("1", 100), ("5", 50), ("15", 150), ("2", None), ("12", None),
    ("222", 200), ("666", 600), ("6666", 1200), ("66666", 2400), ("666666", 4800),
    ("555", 500), ("5551", 600), ("123456", 1500), ("222333", 500),
    ("11", 200), ("111", 1000), ("1111", 2000), ("11111", 4000), ("111111", 8000),
    ("1115", 1050), ("111222", 1200),
    ("22333", None), ("12345", None), ("223344", None), ("222255", 500),
])
def test_standard(dice, want):
    assert pts(dice) == want


@pytest.mark.parametrize("dice,want", [
    ("22333", 500), ("223344", 1000), ("222233", 900), ("666622", 1700),
    ("222333", 2000), ("555666", 2600), ("12345", 500), ("23456", 500),
    ("123455", 550), ("112345", 600), ("123456", 1500),
    ("66655", 700), ("66622", 600), ("22211", 500), ("11155", 1100),
    ("222222", 1600), ("111222", 2700), ("111122", 2500), ("11122", 1000),
])
def test_house(dice, want):
    assert pts(dice, HOUSE) == want


def test_each_house_rule_switches_off_alone():
    for name, dice in [("full_house", "22333"), ("three_pairs", "223344"),
                       ("four_plus_pair", "222233"), ("two_triples", "222333"),
                       ("small_straight", "23456")]:
        off = Rules(house=True, **{name: False})
        assert pts(dice, off) == pts(dice, STD), name


def test_full_house_is_never_worth_less_than_its_three():
    for three in "123456":
        for two in "123456".replace(three, ""):
            dice = three * 3 + two * 2
            assert pts(dice, HOUSE) >= max(500, pts(three * 3, HOUSE))


def test_best():
    assert best([2, 3, 4, 6], STD) == ((), 0)
    assert best([1, 5, 2, 2, 2, 3], STD) == ((1, 2, 2, 2, 5), 350)


class Fixed:
    """Feeds the game a known list of dice."""
    def __init__(self, dice): self.dice = [int(c) for c in dice]
    def randint(self, a, b): return self.dice.pop(0)


def game(dice, rules=STD, totals=(0, 0)):
    return Game([Player(f"P{i}", total=t) for i, t in enumerate(totals)], rules, Fixed(dice))


def test_keep_roll_and_bank():
    g = game("152346" + "66642")
    g.roll()
    with pytest.raises(ValueError):
        g.keep([2])                 # a 2 scores nothing
    with pytest.raises(ValueError):
        g.roll()                    # must keep something first
    g.keep([0])
    g.roll()
    g.keep([1, 2, 3])
    g.bank()
    assert g.players[0].total == 700 and g.current == 1


def test_bust_loses_turn_points():
    g = game("122346" + "22346")
    g.roll(); g.keep([0]); g.roll()
    assert g.phase == BUST
    g.end_bust()
    assert g.players[0].total == 0 and g.current == 1


def test_hot_dice_gives_six_back():
    g = game("123456")
    g.roll(); g.keep(range(6))
    assert g.hot and len(g.active) == 6 and g.turn_points == 1500


def test_opening_score():
    g = game("122346" + "55523", HOUSE)
    g.roll(); g.keep([0])
    assert not g.can_bank(499) and g.can_bank(500)
    with pytest.raises(ValueError):
        g.bank()
    g.roll(); g.keep([1, 2, 3]); g.bank()
    assert g.players[0].total == 600
    assert g.on_board(g.players[0]) and not g.on_board(g.players[1])


def test_final_round_gives_everyone_else_one_turn():
    g = game("122346" * 3, totals=(9000, 9900, 9950))
    g.set_first(1)
    for _ in range(3):
        assert g.phase == READY
        g.roll(); g.keep([0]); g.bank()
    assert g.phase == OVER and g.final_by == 1
    assert [p.name for p in g.winners] == ["P2"]


def test_final_round_tie_is_shared():
    g = game("122346" * 2, totals=(9900, 9900))
    g.roll(); g.keep([0]); g.bank()
    g.roll(); g.keep([0]); g.bank()
    assert g.phase == OVER and len(g.winners) == 2


def test_roll_off_reports_ties():
    rolls, top = game("565").roll_off([0, 1, 2])
    assert rolls == {0: 5, 1: 6, 2: 5} and top == [1]
    assert game("66").roll_off([0, 1])[1] == [0, 1]


@pytest.mark.parametrize("dice,need", [
    ("123345", 6), ("123356", 4), ("233456", 1), ("112345", 6), ("123456", None),
    ("112234", None), ("111234", None), ("122345", 6)])
def test_straight_chance(dice, need):
    g = game(dice, HOUSE)
    g.roll()
    chance = g.straight_chance()
    assert (chance and chance[1]) == need
    if chance:
        a, b = chance[0]
        assert g.values[a] == g.values[b]


def test_straight_chance_needs_the_rule_and_six_dice():
    for rules in (STD, Rules(house=True, chase_straight=False)):
        g = game("123345", rules)
        g.roll()
        assert g.straight_chance() is None
        with pytest.raises(ValueError):
            g.chase_straight()
    g = game("123345" + "12334", HOUSE)
    g.roll(); g.keep([0]); g.roll()
    assert g.straight_chance() is None


def test_chasing_hits_or_busts():
    g = game("123345" + "6", HOUSE)
    g.roll(); g.chase_straight()
    assert g.phase == CHOOSE and g.keep(range(6)).points == 1500 and g.hot
    g = game("123345" + "1", HOUSE)     # a 1 would score, but a miss is a bust
    g.roll(); g.chase_straight()
    assert g.phase == BUST


def test_computer_chases_only_when_it_pays():
    g = game("123345", HOUSE)
    g.roll()
    assert not ai.wants_straight(g)     # 500 for the small straight is better


def test_a_higher_level_dares_more():
    def banks(level, dice, points):
        g = game(dice, replace(STD, level=level))
        g.player.total, g.turn_points = 3000, points
        g.roll()
        return ai.decide(g)[1]
    spots = [(dice, points) for dice in ("122346", "152346", "112346", "222346", "552346")
             for points in range(0, 1000, 50)]
    stops = [sum(banks(level, *spot) for spot in spots) for level in LEVELS]
    assert stops[0] > stops[1] > stops[2] > 0


def test_hard_goes_for_the_win_in_the_final_round():
    g = game("122346", replace(STD, level="hard"))
    g.players[1].total, g.final_by = 10_400, 1
    g.player.total = 9000
    g.roll()
    assert not ai.decide(g)[1]          # 100 points would only lose politely


@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("rules", [STD, HOUSE])
def test_computer_players_finish_games(rules, level):
    rules = replace(rules, level=level)
    for seed in range(40):
        g = Game([Player("A", True), Player("B", True), Player("C", True)], rules,
                 random.Random(seed))
        for _ in range(5000):
            if g.phase == OVER:
                break
            if g.phase == READY:
                g.roll()
            if g.phase == BUST:
                g.end_bust()
            elif ai.wants_straight(g):
                g.chase_straight()
            elif g.phase == CHOOSE:
                keep, stop = ai.decide(g)
                g.keep(keep)
                if stop:
                    g.bank()
        assert g.phase == OVER and g.leader_total >= 10_000
        assert max(len(p.history) for p in g.players) < 80
