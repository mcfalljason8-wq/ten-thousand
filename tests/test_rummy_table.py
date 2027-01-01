"""The Rummy table, played with clicks and keys."""
import random

import pygame
import pytest

from tests.test_net import tick, world  # noqa: F401
from tenthousand import app as A
from tenthousand import rummy as R
from tenthousand import rummy_ai as AI
from tenthousand import rummy_table as T
from tests.test_rummy import c


@pytest.fixture
def app(world):  # noqa: F811
    return world()


def click_hand(app, cards):
    t = app.scene
    for card in cards:
        if card == t.game.must:
            assert card in t.selected           # held up already
            continue
        x, y = next((x, y) for k, x, y in t.hand_spots() if k == card)
        tick(app, dt=0, click=(x + 5, y + 60))
        assert card in t.selected


def settle(app, check=lambda t: t.mine, limit=4000):
    t = app.scene
    for _ in range(limit):
        if t.mode == "over" or check(t):
            return
        t.update(.05)
    raise AssertionError(f"waited too long: {t.news}")


def my_move(app):
    """One step of a person who thinks like the computer but uses the mouse."""
    t, game = app.scene, app.scene.game
    if game.phase == R.DRAW:
        at = AI.choose_draw(game)
        if at is None:
            tick(app, dt=0, click=(80, 530))
            assert game.phase == R.PLAY
        else:
            before = len(game.hand)
            tick(app, dt=0, click=(T.PATH[0] + t.path_step() * at + 3, T.PATH[1] + 50))
            assert len(game.hand) > before
    elif play := AI.choose_play(game):
        cards, target = play
        click_hand(app, cards)
        runs = [list(r.cards) for r in game.runs]
        tick(app, dt=0, click=(1100, 527))
        if t.choice:
            k = t.choice.index(target)
            tick(app, dt=0, click=(1040 + 145 * (k % 2), 554 + 46 * (k // 2)))
        assert [list(r.cards) for r in game.runs] != runs
    else:
        card = AI.choose_discard(game)
        click_hand(app, [card])
        tick(app, dt=0, click=(1040, 586))
        assert game.path[-1] == card
    assert t.selected == ([game.must] if game.current == 0 and game.must is not None else []) and not t.choice


@pytest.mark.parametrize("computers", [1, 3, 5])
def test_whole_game_by_mouse(app, computers):
    app.settings.players[0][0] = "Ann"
    tick(app, click=(640, 240))                   # Rummy
    assert isinstance(app.scene, T.RummySetup)
    app.settings.rummy.update(computers=computers, target=150)
    tick(app, click=(1100, 746))
    t = app.scene
    assert isinstance(t, T.RummyTable) and len(t.game.names) == computers + 1 and t.game.names[0] == "Ann"
    assert t.game.current == 1, "I deal, so the next one begins"
    t.game.rng = t.rng = random.Random(computers)
    for _ in range(3000):
        settle(app)
        if t.mode == "over":
            tick(app)                           # shows the result
            assert t.game.rounds
            if t.game.winners:
                break
            dealer = t.game.dealer
            tick(app, keys=[pygame.K_RETURN])
            assert t.mode == "play" and t.game.dealer == (dealer + 1) % (computers + 1)
            continue
        my_move(app)
    assert max(t.game.totals) >= 150
    tick(app, keys=[pygame.K_RETURN])
    assert isinstance(app.scene, T.RummyTable) and app.scene is not t and app.scene.game.totals == [0] * (computers + 1)


def start(app, *hands, path="KD", deck="9C 9D 9H 2C", runs=()):
    """A table where I am on turn."""
    t = app.scene = T.RummyTable(app, [f"P{i}" for i in range(len(hands))], 500, random.Random(1))
    game = t.game
    game.hands, game.path, game.deck, game.runs = [c(h) for h in hands], c(path), c(deck)[::-1], []
    for owner, cards in runs:
        game.put(c(cards), None, owner)
    game.dealer = game.current = len(hands) - 1
    game.next_turn()
    t.wait = 0
    return t


def test_choosing_where_a_card_goes(app):
    t = start(app, "5S KC QC", "2S 3S", runs=[(1, "5H 5C 5D"), (1, "6S 7S 8S")])
    tick(app, dt=0, keys=[pygame.K_SPACE])
    click_hand(app, c("5S"))
    tick(app, dt=0, keys=[pygame.K_l])
    assert t.choice == [0, 1] and t.place_name(0) == "Kill the 5s" and t.place_name(1) == "On 6–8 spades"
    tick(app, dt=0, click=(1190, 554))
    assert t.game.runs[1].cards == c("5S 6S 7S 8S")
    # Or by clicking the run itself
    t = start(app, "5S KC QC", "2S 3S", runs=[(1, "5H 5C 5D"), (1, "6S 7S 8S")])
    tick(app, dt=0, keys=[pygame.K_SPACE])
    for _ in range(80):
        tick(app)
    click_hand(app, c("5S"))
    s = t.sprites[c("5D")[0]]
    tick(app, dt=0, click=(s.x + s.w / 2, s.y + 20))
    assert t.game.runs[0].dead


def test_picking_up_with_the_mouse(app):
    t = start(app, "4H 5H 9S", "2S 3S", path="QD 6H JC")
    tick(app, dt=0, click=(T.PATH[0] + 3, T.PATH[1] + 50))
    assert t.game.phase == R.DRAW and "You need a run with the Q of diamonds" in t.toast[0]
    tick(app, dt=0, click=(T.PATH[0] + t.path_step() + 3, T.PATH[1] + 50))
    six = c("6H")[0]
    assert t.game.must == six and t.selected == [six] and "go with the 6 of hearts" in t.hint()
    click_hand(app, c("9S"))
    assert "6 of hearts first" in t.hint()
    tick(app, dt=0, keys=[pygame.K_d])
    assert c("9S")[0] in t.game.hand
    # It stays held up; anything else can be put back
    for card in (six, *c("9S")):
        x, y = next((x, y) for k, x, y in t.hand_spots() if k == card)
        tick(app, dt=0, click=(x + 5, y + 60))
    assert t.selected == [six] and "has to be in this run" in t.toast[0]
    click_hand(app, c("4H 5H"))
    tick(app, dt=0, keys=[pygame.K_l])
    assert t.game.runs[0].cards == c("4H 5H 6H") and not t.selected and t.game.must is None


def test_only_runs_that_can_grow_stay_face_up(app):
    t = start(app, "5S KC QC", "2S 3S", runs=[(1, "5H 5C 5D"), (0, "6S 7S 8S"), (1, "9H 10H JH")])
    up = lambda text: {t.sprites[card].face for card in c(text)}
    settle_for = lambda s: [tick(app, dt=.05) for _ in range(round(s / .05))]
    settle_for(2.5)
    assert up("5H 5C 5D 6S 7S 8S 9H 10H JH") == {1}
    t.game.draw()
    assert t.game.current == 0
    t.lay(c("5S"), 0)
    settle_for(.6)
    assert up("5H 5C 5D 5S") == {1}, "time to see what was played"
    settle_for(2.5)
    assert up("5H 5C 5D 5S") == {0} and up("6S 7S 8S 9H 10H JH") == {1}


def test_not_discarding_what_was_just_picked_up(app):
    t = start(app, "4H 5H 6H", "2S 3S", path="QD KD")
    tick(app, dt=0, click=(T.PATH[0] + t.path_step() + 30, T.PATH[1] + 50))
    click_hand(app, c("KD"))
    tick(app, dt=0, keys=[pygame.K_d])
    assert c("KD")[0] in t.game.hand and t.game.current == 0 and "discard another card" in t.hint()
    click_hand(app, c("4H 5H 6H"))
    t.selected = c("4H 5H 6H")
    tick(app, dt=0, keys=[pygame.K_l])
    assert not t.game.runs and "leaves only the card you just picked up" in t.hint()


def test_calling_a_rummy(app):
    t = start(app, "KS QH", "7H 9S KC", "2D 4C", runs=[(1, "4H 5H 6H")])
    t.game.current = 1
    t.game.draw()
    t.rng.random = lambda: .99                  # the computers overlook it
    t.discard(c("7H")[0])
    assert not t.callers
    tick(app, dt=0, click=(T.PATH[0] + t.path_step() + 30, T.PATH[1] + 50))
    assert t.game.pot(0) == 5 and "You get the 7 of hearts" in t.toast[0] and t.game.path == c("KD")
    tick(app, dt=0, keys=[pygame.K_r])
    assert "does not play" in t.toast[0]
    # A computer is quicker
    t = start(app, "7H KS QH", "9S KC", "2D 4C", runs=[(1, "4H 5H 6H")])
    t.rng.random = lambda: 0
    t.draw_card()
    t.discard(c("7H")[0])
    assert len(t.callers) == 2
    t.callers, t.wait = [[.1, 2]], 5
    for _ in range(4):
        tick(app)
    assert t.game.pot(2) == 5 and "P2 gets" in t.toast[0]


@pytest.mark.parametrize("level", list(AI.LEVELS.values()), ids=list(AI.LEVELS))
def test_computers_do_not_look_at_hidden_cards(level):
    """What they choose is the same whatever is in the others' hands and in the deck."""
    rng = random.Random(4)
    for seed in range(60):
        game = R.Rummy("ABC", 500, random.Random(seed))
        for _ in range(seed % 25):
            if game.phase == R.DRAW:
                at = AI.choose_draw(game, level)
                game.draw() if at is None else game.take(at)
            elif play := AI.choose_play(game, rng, level):
                game.lay(*play)
            elif game.phase == R.PLAY:
                game.discard(AI.choose_discard(game, level))
        if game.phase == R.OVER:
            continue

        def choice():
            if game.phase == R.DRAW:
                return AI.choose_draw(game, level)
            return AI.choose_play(game, random.Random(1), level), not game.must and AI.choose_discard(game, level)
        before = choice()
        # What was picked up from the path was seen by all, so it stays where it is
        hidden = game.deck + [x for k, h in enumerate(game.hands) if k != game.current for x in h if x not in game.shown[k]]
        rng.shuffle(hidden)
        for k, h in enumerate(game.hands):
            if k != game.current:
                game.hands[k] = [x if x in game.shown[k] else hidden.pop() for x in h]
        game.deck = hidden
        assert choice() == before


def tie(app, totals, sudden=True):
    t = app.scene = T.RummyTable(app, [f"P{i}" for i in range(len(totals))], 500, random.Random(1), "hard", sudden)
    t.game.finish(None)
    t.game.totals, t.mode = list(totals), "over"
    tick(app)
    return t


def test_sudden_death_by_mouse(app):
    t = tie(app, [510, 510, 300, 510])
    tick(app, keys=[pygame.K_RETURN])
    assert t.mode == "sudden" and t.duel.players == [0, 1, 3]
    t.duel.cards.update({0: c("QD 2S 3S"), 1: c("QC QS QH"), 3: c("9D 9C 9H")})
    x, y = t.sudden_layout()[1][0]
    tick(app, click=(x + 40, y + 50))
    assert t.duel.picks[0] == 0
    tick(app, click=(x + 92 + 40, y + 50))
    assert t.duel.picks[0] == 0, "no second thoughts"
    for _ in range(200):
        tick(app)
    assert t.turned == 1 and t.duel.best == [0, 1]
    tick(app, keys=[pygame.K_RETURN])
    assert t.duel.players == [0, 1] and t.turned < 0
    t.duel.cards.update({0: c("QD AS 3S"), 1: c("KC KS KH")})
    tick(app, keys=[pygame.K_2])
    for _ in range(200):
        tick(app)
    tick(app, keys=[pygame.K_RETURN])
    assert t.mode == "over" and t.game.winners == [0]
    tick(app, keys=[pygame.K_RETURN])
    new = app.scene
    assert new is not t and new.level is AI.HARD and new.game.sudden and new.game.winners == []


def test_sudden_death_without_me_and_without_the_rule(app):
    t = tie(app, [300, 510, 510])
    tick(app, keys=[pygame.K_SPACE])
    for _ in range(200):
        tick(app)
    assert t.duel.done and 0 not in t.duel.picks
    t = tie(app, [510, 510], sudden=False)
    tick(app, keys=[pygame.K_SPACE])
    assert t.mode == "play" and len(t.game.rounds) == 1, "another round decides"


def test_menu_rules_and_settings(app):
    tick(app, click=(640, 240))                   # Rummy
    tick(app, click=(740, 295))
    tick(app, typed="7x5")
    tick(app, keys=[pygame.K_RETURN])
    assert app.settings.rummy["target"] == 75
    for _ in range(6):
        tick(app, click=(190, 655))
    assert app.settings.rummy["computers"] == 5
    tick(app, click=(537, 268 + 58 * 5))
    assert app.settings.rummy["computers"] == 4
    tick(app, click=(1100, 535))
    tick(app, click=(1150, 632))
    tick(app, keys=[pygame.K_ESCAPE])
    assert isinstance(app.scene, A.Home) and A.Settings().rummy == {"target": 75, "computers": 4, "level": "hard", "sudden": True}
    app.scene = T.RummyTable(app, ["Ann", "Bo"], 500)
    t = app.scene
    tick(app, keys=[pygame.K_ESCAPE])
    assert app.overlay == "menu"
    wait = t.wait
    tick(app)
    assert t.wait == wait, "the menu stops the clock"
    tick(app, keys=[pygame.K_ESCAPE])
    app.overlay = "scoring"
    tick(app)
    tick(app, keys=[pygame.K_ESCAPE])
    assert app.overlay is None
    t.quit_game()
    assert isinstance(app.scene, T.RummySetup)


def test_records_of_rummy(app):
    def play(mine, theirs, level="hard", rounds=((40, 0, 40), (10, 25, -15))):
        t = app.scene = T.RummyTable(app, ["Ann", "Ruby"], 100, random.Random(1), level)
        t.game.totals, t.game.rounds = [mine, theirs], [list(rounds)] * 3
        t.game.phase, t.game.out, t.wait = R.OVER, 0, 0
        t.update(.05)
        assert t.mode == "over"
        tick(app)
        return t
    book = app.records
    play(60, 20)
    assert {k: b["value"] for k, b in book.best.items()} == {"r_round": 40}, "the game goes on, and Ruby is a computer"
    play(20, 110)
    assert "r_win" not in book.best and "r_level" not in book.best
    t = play(120, 30, "medium", ((20, 45, -25), (60, 0, 60)))
    assert {k: b["value"] for k, b in book.best.items()} == {
        "r_round": 40, "r_left": 45, "r_win": 120, "r_margin": 90, "r_close": 90, "r_quick": 3, "r_level": 2}
    assert t.broken == 6 and t.praise == "6 new records this round" and book.best["r_level"]["name"] == "Ann"
    play(105, 100)
    assert book.value("r_level") == 3 and book.value("r_close") == 5 and book.value("r_win") == 120
    play(105, 100, "easy")
    assert book.value("r_level") == 3
    # A tie, settled in sudden death
    book.clear(book.best)
    t = play(110, 110)
    assert "r_win" not in book.best and not t.game.winners
    t.sudden_next([1])
    assert "r_win" not in book.best
    t.sudden_next([0])
    assert book.value("r_close") == 0 and "r_margin" not in book.best and book.value("r_level") == 3
    # Picking up a lot of cards, from the menu and the setup to the page of Rummy
    t.report("take", 1, c("5H 6H 9S"))
    t.report("take", 0, c("5H 6H"))
    t.report("take", 0, c("5H"))
    assert book.value("r_take") == 2
    app.scene = T.RummySetup(app)
    tick(app)
    tick(app, click=(629, 747))
    assert app.overlay == "records" and app.book == "rummy"
    tick(app, keys=[pygame.K_ESCAPE])
    assert app.overlay is None
