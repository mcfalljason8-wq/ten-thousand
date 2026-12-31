"""The rules of Rummy as they were described, and whole games between computers."""
import random

import pytest

from tenthousand import rummy as R
from tenthousand import rummy_ai as AI


def c(text):
    """'10H 3S' as cards"""
    cards = [R.SUITS.index({"S": "spades", "H": "hearts", "C": "clubs", "D": "diamonds"}[t[-1]]) * 13
             + R.RANKS.index(t[:-1]) - 1 for t in text.split()]
    return cards


def table(*hands, path="KD", deck="9C 9D 9H 2C", runs=(), target=500):
    """A round under way. The first hand is on turn; the last player dealt."""
    game = R.Rummy([f"P{i}" for i in range(len(hands))], target, random.Random(1))
    game.dealer = len(hands) - 1
    game.hands, game.path, game.deck, game.runs = [c(h) for h in hands], c(path), c(deck)[::-1], []
    for owner, cards in runs:
        game.put(c(cards), None, owner)
    game.current = game.dealer
    game.next_turn()
    return game


def test_the_deal():
    game = R.Rummy("ABC", rng=random.Random(2))
    assert game.dealer == 0 and game.current == 1, "whoever makes the game deals; the next to the left begins"
    assert [len(h) for h in game.hands] == [7] * 3 and len(game.path) == 1 and len(game.deck) == 52 - 22
    game.finish(None)
    game.deal()
    assert game.dealer == 1 and game.current == 2
    assert len(R.Rummy("ABCDEF").deck) == 9


@pytest.mark.parametrize("cards,kind", [
    ("4H 5H 6H", "series"), ("6H 4H 5H", "series"), ("AH 2H 3H", "series"), ("QH KH AH", "series"), ("10H JH QH KH AH", "series"),
    ("AH 2H 3H 4H 5H 6H 7H 8H 9H 10H JH QH KH", "series"), ("8H 8S 8C", "set"), ("8H 8S 8C 8D", "set"),
    ("4H 5H", None), ("KH AH 2H", None), ("4H 5H 7H", None), ("4H 5S 6H", None), ("8H 8S", None), ("8H 8S 9S", None), ("QH KH AH 2H", None)])
def test_runs(cards, kind):
    run = R.new_run(c(cards))
    assert (run and run.kind) == kind


def test_card_values():
    assert [R.value(x) for x in c("2S 9S 10S JS QS KS AS")] == [5, 5, 10, 10, 10, 10, 15]
    for cards, points in (("AH 2H 3H", 15), ("QH KH AH", 35), ("AH AS AC", 45), ("9H 10H JH", 25)):
        run = R.new_run(c(cards))
        assert sum(map(run.points, run.cards)) == points


def test_an_ace_does_not_go_around():
    low, high = R.new_run(c("AH 2H 3H")), R.new_run(c("QH KH AH"))
    assert not low.with_cards(c("KH")) and not high.with_cards(c("2H"))
    assert low.with_cards(c("4H")) == c("AH 2H 3H 4H") and high.with_cards(c("JH")) == c("JH QH KH AH")
    assert R.new_run(c("2H 3H 4H")).with_cards(c("AH")) == c("AH 2H 3H 4H")
    assert R.new_run(c("JH QH KH")).with_cards(c("AH")) == c("JH QH KH AH")


def test_playing_off_of_runs():
    game = table("3H 2H 4S 8D KC", "9S 9H", runs=[(1, "4H 5H 6H"), (1, "8S 8C 8H")])
    assert game.targets(c("3H")) == [], "draw first"
    game.draw()
    assert game.lay(c("3H"), 0) and game.runs[0].cards == c("3H 4H 5H 6H")
    assert game.lay(c("2H"), 0), "and it can be played off of again"
    assert game.targets(c("8D")) == [1] and not game.runs[1].dead
    assert game.lay(c("8D"), 1) and game.runs[1].dead
    assert game.pot(0) == 15 and game.pot(1) == 30
    assert game.targets(c("4S")) == [] and not game.lay(c("KC"), None)


@pytest.mark.parametrize("runs, done", [
    (["5H 5C 5D"], [False]), (["5H 5C 5D 5S"], [True]), (["5H 5C 5D", "4S 5S 6S"], [True, False]),
    (["3H 4H 5H", "2H 2C 2D"], [False, False]), (["3H 4H 5H", "2H 2C 2D", "6H 6C 6D"], [True, False, False]),
    (["AH 2H 3H", "4H 4C 4D"], [True, False]), (["QH KH AH", "JH JC JD"], [True, False]),
    (["JH QH KH", "10H 10C 10D"], [False, False]), (["JH QH KH", "10H 10C 10D", "AH AC AS"], [True, False, False]),
    (["AH 2H 3H 4H 5H 6H 7H 8H 9H 10H JH QH KH"], [True])])
def test_runs_nobody_can_add_to(runs, done):
    game = R.Rummy(["A", "B"])
    game.runs = [R.new_run(c(r)) for r in runs]
    assert [game.finished(r) for r in game.runs] == done
    for run in game.runs:
        table = {card for r in game.runs for card in r.cards}
        assert game.finished(run) == (not any(run.with_cards([card]) for card in range(52) if card not in table))


def test_cards_of_a_kind_do_not_continue_a_series():
    """5H lies in a set, so 3H 4H cannot go on with 6H; but a card may go to a series instead of a set."""
    game = table("6H 5S 9S KC", "2S 3S", runs=[(1, "2H 3H 4H"), (1, "5H 5C 5D"), (1, "6S 7S 8S")])
    game.draw()
    assert game.targets(c("6H")) == []
    assert game.targets(c("5S")) == [1, 2], "kill the fives, or on with the spades"
    assert game.lay(c("5S"), 2) and game.runs[2].cards[0] == c("5S")[0] and not game.runs[1].dead


def test_picking_up_from_the_path():
    game = table("4H 5H 9S", "2S 3S", path="QD 6H JC KD 7C")
    assert [game.can_take(i) for i in range(5)] == [False, True, False, False, True], "the top card is always free"
    assert game.take(1) == c("6H JC KD 7C") and game.path == c("QD")
    assert not game.can_discard(c("9S")[0]), "first a run with the card one started with"
    assert game.targets(c("9S")) == [] and game.lay(c("4H 5H 6H"))
    assert sorted(game.hand) == sorted(c("9S JC KD 7C"))
    assert game.discard(c("KD")[0]) and game.path == c("QD KD") and game.current == 1, "only the first card had to be played"
    # With cards that are picked up along with it, and off of a run on the table
    assert table("4H 9S", "2S", path="6H 5H KD").can_take(0)
    assert table("9S KS", "2S", path="7H KD", runs=[(1, "4H 5H 6H")]).can_take(0)
    assert table("7H KS", "2S", path="8H KD", runs=[(1, "4H 5H 6H")]).can_take(0)
    assert not table("9S KS", "2S", path="8H KD", runs=[(1, "4H 5H 6H")]).can_take(0)
    game = table("9S KS", "2S", path="JC")
    assert game.take(0) and game.must is None and game.discard(c("9S")[0])


def test_the_card_just_picked_up_is_not_discarded_again():
    kd, nine = c("KD 9S")
    game = table("4H 5H 6H 9S", "2S KS AS", path="KD")
    game.take(0)
    assert not game.can_discard(kd) and not game.discard(kd) and game.current == 0
    assert game.lay(c("4H 5H 6H")) and not game.can_discard(kd) and game.discard(nine)
    game.draw(), game.discard(c("2S")[0])
    game.draw()
    assert game.can_discard(kd), "on a later turn it may go"
    # Laying down everything else would leave nothing to discard
    game = table("4H 5H 6H", "2S KS", path="KD")
    game.take(0)
    assert game.strands(c("4H 5H 6H")) and game.targets(c("4H 5H 6H")) == [] and not game.lay(c("4H 5H 6H"))
    assert game.discard(c("4H")[0])
    # Unless that card is played itself
    game = table("4H 5H", "2S KS", path="6H")
    game.take(0)
    assert game.lay(c("4H 5H 6H")) and not game.hands[0]


def test_after_digging_deeper_only_the_first_card_has_to_be_played():
    kd, jack, nine = c("KD JC 9S")
    for card in (kd, jack, nine):
        game = table("4H 5H 9S", "2S KS", path="6H JC KD")
        game.take(0)
        assert not any(map(game.can_discard, game.hand)), "first the run"
        assert game.lay(c("4H 5H 6H")) and all(map(game.can_discard, (kd, jack, nine)))
        assert game.discard(card) and game.current == 1 and game.path == [card]
    # That may be the last card, which ends the round
    game = table("4H 5H", "2S KS", path="6H KD")
    assert game.can_take(0) and game.take(0) and game.lay(c("4H 5H 6H")) and not game.strands([kd])
    assert game.discard(kd) and game.phase == R.OVER and game.out == 0
    # What the server tells the others allows it, too, also those of 2.4.0 and 2.5.0
    game = table("4H 5H 9S", "2S KS", path="6H JC KD")
    game.take(0)
    assert game.taken == ()


@pytest.mark.parametrize("level", list(AI.LEVELS.values()), ids=list(AI.LEVELS))
def test_computers_never_discard_the_top_card_they_picked_up(level):
    """Nor do they ever get stuck because of that. From deeper down they may discard any but the first."""
    dug = 0
    for seed in range(14):
        rng = random.Random(seed)
        game = R.Rummy(["A", "B", "C"][:2 + seed % 2], 500, rng)
        for _ in range(300):
            if game.phase == R.OVER:
                break
            who, at = game.current, AI.choose_draw(game, level)
            got = [] if at is None else game.take(at)
            assert at is None or got
            dug += len(got) > 1
            if at is None:
                game.draw()
            while game.current == who and game.phase == R.PLAY and (play := AI.choose_play(game, rng, level)):
                assert game.lay(*play)
            if game.current == who and game.phase == R.PLAY and game.hand:
                card = AI.choose_discard(game, level)
                assert card not in (got if len(got) == 1 else got[:1]) and game.discard(card)
        assert game.phase == R.OVER
    assert dug > 5


def test_going_out():
    game = table("4H 5H 6H 9S", "2S KS AS", runs=[(1, "8D 8C 8H")], deck="KD 3C")
    game.draw()
    game.lay(c("4H 5H 6H"))
    game.discard(c("9S")[0])
    game.draw()
    assert game.phase == R.PLAY and game.current == 1
    game = table("4H 5H 6H", "2S KS AS", runs=[(1, "8D 8C 8H")], deck="KD")
    game.draw()
    game.lay(c("4H 5H 6H"))
    assert game.discard(c("KD")[0]) and game.phase == R.OVER and game.out == 0
    assert game.rounds == [[(15, 0, 15), (15, 30, -15)]] and game.totals == [15, -15]


def test_floating():
    game = table("4H 5H", "2S KS", deck="6H 9C 7H JD 3C")
    game.draw()
    game.lay(c("4H 5H 6H"))
    assert game.current == 1 and game.phase == R.DRAW, "nothing left to discard: the turn goes on"
    game.draw()
    game.discard(c("2S")[0])
    assert game.current == 0 and game.floating
    assert not game.can_take(len(game.path) - 1), "a floating player draws from the deck"
    game.draw()
    assert not game.can_discard(c("7H")[0]), "it plays, so it has to be played"
    assert game.lay(c("7H"), 0) and game.current == 1, "and floats on"
    game.draw()
    game.discard(c("KS")[0])
    game.draw()
    assert game.discard(c("3C")[0]) and game.out == 0


def test_rummy_on_the_board():
    def start():
        game = table("7H 9S KS", "2S 3D", "JC QD", runs=[(1, "4H 5H 6H")], deck="9C 9D 9H 2C")
        game.draw()
        return game
    game = start()
    game.discard(c("9S")[0])
    assert not any(game.can_call(k) for k in range(3))
    game = start()
    game.discard(c("7H")[0])
    assert [game.can_call(k) for k in range(3)] == [False, True, True], "not by whoever overlooked it"
    assert game.call(2) == c("7H")[0] and game.pot(2) == 5 and game.path == c("KD") and game.current == 1
    assert game.call(1) is None, "only the first"
    game = start()
    game.discard(c("7H")[0])
    game.draw()
    assert game.can_call(2), "still there while the next player thinks"
    game.discard(c("2S")[0])
    assert not game.can_call(2) and not game.can_call(0), "covered"
    game = start()
    game.discard(c("7H")[0])
    game.take(len(game.path) - 1)
    assert not game.can_call(2)


def test_the_deck_runs_out():
    """Then the round goes on only as long as someone can play."""
    game = table("4H 9S", "2S KS", path="QD 3C JC", deck="9C")
    game.draw()
    game.discard(c("9S")[0])
    assert game.phase == R.OVER and game.out is None, "nobody can play anything"
    assert game.rounds[-1] == [(0, 10, -10), (0, 15, -15)]
    # The next player cannot, but the one after can, with a card from the path
    game = table("4H 9S", "2S KS", "7H 5H QC", path="6H 3C JC", deck="9C")
    game.draw()
    game.discard(c("9S")[0])
    assert game.current == 2 and game.phase == R.DRAW
    assert [game.can_take(i) for i in range(4)] == [True, False, False, False], "not even the top card, unless it plays"
    game.take(0)
    assert game.must == c("6H")[0] and game.lay(c("5H 6H 7H"))
    # One may also play from the hand without drawing
    game = table("4H 9S", "8H KS 2D", path="3C", deck="9C", runs=[(0, "5H 6H 7H")])
    game.draw()
    game.discard(c("9S")[0])
    assert game.current == 1 and game.draw() is None and game.phase == R.PLAY
    assert game.lay(c("8H"), 0) and game.discard(c("KS")[0])
    assert game.current == 0, "who holds the 4H"
    # Floating players have nothing to play with, and a claimed rummy can end it
    assert table("", "2S KS", path="QD", deck="").phase == R.OVER
    game = table("8H 9S", "7H KS", "2D KC", path="3C", deck="9C", runs=[(0, "4S 5S 6S"), (1, "9H 10H JH")])
    game.draw()
    game.discard(c("8H")[0])
    assert game.current == 1 and game.can_call(2)
    game.call(2)
    assert game.current == 1, "the 7H plays now"
    game.draw()
    game.lay(c("7H"), 1)
    game.discard(c("KS")[0])
    assert game.phase == R.OVER


def test_winning():
    game = table("4H", "KS", target=100)
    game.totals = [90, 100]
    game.runs = []
    game.put(c("QH KH AH"), None, 0)
    game.finish(0)
    assert game.totals == [120, 90] and game.winners == [0]
    game.totals = [120, 120]
    assert game.winners == [], "a tie is played off"
    game.totals = [99, -10]
    assert game.winners == []


def test_sudden_death():
    game = table("4H", "KS", "KD", target=100)
    game.finish(None)
    game.totals = [120, 120, 90]
    assert game.tied == [0, 1] and game.winners == []
    duel = R.SuddenDeath(game.tied, random.Random(3))
    assert set(duel.cards) == {0, 1} and len({x for h in duel.cards.values() for x in h}) == 6
    duel.cards = {0: c("KD 2S 3S"), 1: c("AH KC 5D")}
    assert not duel.pick(2, 0) and not duel.pick(0, 3), "only who is tied, one of three"
    assert duel.pick(0, 0) and not duel.pick(0, 1), "one pick each"
    assert not duel.done and duel.best == []
    duel.pick(1, 0)
    assert duel.done and duel.best == [1], "an ace beats a king"
    game.champion = duel.best[0]
    assert game.winners == [1] and game.tied == []
    # Three tied: the lowest is out, the other two go again
    duel = R.SuddenDeath([0, 2, 3], random.Random(3))
    duel.cards = {0: c("QD 2S 3S"), 2: c("AH QC 5D"), 3: c("10D 4C 4D")}
    duel.pick(0, 0), duel.pick(2, 1), duel.pick(3, 0)
    assert duel.best == [0, 2]
    duel.again()
    assert duel.players == [0, 2] and duel.picks == {} and all(len(h) == 3 for h in duel.cards.values())


def test_everyone_sees_what_is_picked_up():
    game = table("4H 5H 9S", "2S 3S", path="QD 6H JC KD 7C")
    game.take(1)
    assert game.shown == [c("6H JC KD 7C"), []]
    game.lay(c("4H 5H 6H"))
    game.discard(c("9S")[0])
    assert game.shown == [c("JC KD 7C"), []]
    game.draw()
    assert game.shown[1] == [], "what comes from the deck stays hidden"
    game.discard(c("2S")[0]), game.draw(), game.discard(c("KD")[0])
    assert game.shown == [c("JC 7C"), []]


def test_hard_holds_the_ace_that_may_still_play():
    """10 J Q of spades are down and the king is not seen yet: the ace of spades is worth waiting with."""
    game = table("AS 4D 9C 6H 2H", "2D 3H 7H 7D 8S", path="3C", deck="8H 9D 9H 2C KS JD 5C 10D QC",
                 runs=[(1, "10S JS QS")])
    game.draw()
    assert AI.choose_discard(game, AI.HARD) != c("AS")[0]
    # With the king of spades gone it is only a danger
    game.runs = []
    game.put(c("KS KD KH KC"), None, 1)
    game.put(c("10S JS QS"), None, 1)
    game.deck.remove(c("KS")[0])
    assert AI.choose_discard(game, AI.HARD) == c("AS")[0]


def test_hard_does_not_give_away_what_someone_collects():
    game = table("8D 4C JH QH", "2D 3H 8H 8C", path="KS", deck="8S 9D 9H 2C JD 5C 10D QC")
    game.draw()
    game.shown[1] = c("8H 8C")
    assert AI.Mind(game, AI.HARD).gift(c("8D")[0]) > 12 > AI.Mind(game, AI.HARD).gift(c("4C")[0])
    assert AI.choose_discard(game, AI.HARD) == c("4C")[0]


def test_two_players_do_not_swap_the_top_card_forever():
    game = table("4H 9S 2C", "2S KS 7D")
    game.quiet = 4
    assert AI.choose_draw(game, AI.HARD) is None and AI.choose_draw(game) is None


def play_round(game, rng, level=AI.EASY):
    """The computers play one round out; checks that no card is ever lost or doubled."""
    for turn in range(5000):
        if game.phase == R.OVER:
            return turn
        cards = [*game.deck, *game.path, *(x for h in game.hands for x in h), *(x for r in game.runs for x in r.cards)]
        assert sorted(cards) == list(range(52))
        for run in game.runs:
            assert R.new_run(run.cards) and set(run.owner) == set(run.cards)
        callers = [k for k in range(len(game.names)) if game.can_call(k)]
        if callers and rng.random() < .3:
            assert game.call(rng.choice(callers)) is not None
        elif game.phase == R.DRAW:
            at = AI.choose_draw(game, level)
            deck = len(game.deck)
            assert (game.draw() is not None) == bool(deck) if at is None else game.take(at)
        elif play := AI.choose_play(game, rng, level):
            assert game.lay(*play)
        else:
            assert game.discard(AI.choose_discard(game, level))
    raise AssertionError("the round never ended")


@pytest.mark.parametrize("level", list(AI.LEVELS.values()), ids=list(AI.LEVELS))
@pytest.mark.parametrize("players", [2, 3, 4, 6])
def test_computers_play_whole_games(players, level):
    outs, turns, calls = 0, [], 0
    for seed in range(6 if level is AI.EASY else 3):
        rng = random.Random(seed)
        game = R.Rummy([str(i) for i in range(players)], 300, rng)
        for _ in range(100):
            turns.append(play_round(game, rng, level))
            outs += game.out is not None
            for (pot, left, score), hand in zip(game.rounds[-1], game.hands):
                assert score == pot - left and left == sum(map(R.value, hand))
            if game.winners:
                break
            game.deal()
        assert game.winners and max(game.totals) >= 300
        assert game.totals == [sum(r[k][2] for r in game.rounds) for k in range(players)]
    assert outs > (.9 if players < 5 else .3) * len(turns)     # with six the deck is soon used up
    print(players, "rounds", len(turns), "steps", sum(turns) / len(turns), "outs", outs)
