"""The Spades table, played with clicks and keys."""
import random

import pygame
import pytest

from tests.test_net import tick, world  # noqa: F401
from tests.test_spades import c, cards
from tenthousand import app as A
from tenthousand import home
from tenthousand import spades as S
from tenthousand import spades_ai as AI
from tenthousand import spades_table as T


@pytest.fixture
def app(world):  # noqa: F811
    return world()


def table(app, seed=1, **more):
    app.scene = T.SpadesTable(app, ["Ann", "Ruby", "Jack", "Pearl"], rng=random.Random(seed), **more)
    return app.scene


def settle(app, check=lambda s: s.mine, limit=4000):
    s = app.scene
    for _ in range(limit):
        if s.mode == "over" or check(s):
            return
        s.update(.05)
    raise AssertionError(f"waited too long: {s.news}")


def spot(s, card):
    return next((x + 8, y + 40) for k, x, y in s.hand_spots() if k == card)


def my_turn(s, hand, trick=(), broken=True):
    """I am to play from these cards, with those on the table."""
    g = s.game
    g.phase, g.bids, g.current, g.broken, g.looked = S.PLAY, [3, 3, 3, 3], 0, broken, [True] * 4
    g.hands[0], g.trick = cards(hand), [((p - len(trick)) % 4, c(t)) for p, t in enumerate(trick)]
    for card in (*g.hands[0], *cards(" ".join(trick))):
        s.sprites.setdefault(card, T.Sprite(*s.middle, s.MID))
    s.wait, s.age = 0, 9
    s.place()
    for sprite in s.sprites.values():
        sprite.arrive()


def test_setup(app):
    app.go_spades()
    s = app.scene
    assert len(s.players) == 4 and s.role(2) == "your partner" and not s.ONLINE
    tick(app, click=(1146, 644))                            # jokers
    tick(app, click=(740 + 169 * 2, 534))                   # hard
    tick(app, click=(740, 366))                             # to 200
    cfg = app.settings.spades
    assert cfg == {"target": 200, "level": "hard", "jokers": True}
    tick(app, click=(524, 268 + 58 * 3))                    # nobody can be taken away
    assert len(app.scene.players) == 4
    tick(app, click=(740, 294))
    for ch in "350":
        tick(app, typed=ch)
    tick(app, keys=[pygame.K_RETURN])
    assert cfg["target"] == 350
    tick(app, keys=[pygame.K_RETURN])
    g = app.scene.game
    assert isinstance(app.scene, T.SpadesTable) and g.jokers and g.target == 350 and app.scene.level is AI.HARD
    assert A.Settings().spades == cfg, "kept for the next time"


def test_bad_settings_are_left_out(app):
    path = A.settings_path()
    app.settings.save()
    text = path.read_text("utf-8").replace('"spades": {\n  "target": 500', '"spades": {\n  "target": -4')
    path.write_text(text, "utf-8")
    assert '"target": -4' in text and A.Settings().spades["target"] == 500


def test_bidding_with_clicks_and_keys(app):
    s = table(app)
    settle(app)
    g = s.game
    assert s.bidding and g.phase == S.BID and [b is None for b in g.bids] == [True, False, False, False]
    tick(app, dt=0, keys=[pygame.K_SPACE])
    assert g.bids[0] is None, "nothing chosen yet"
    tick(app, dt=0, keys=[pygame.K_4])
    assert s.number == 4
    tick(app, dt=0, keys=[pygame.K_LEFT])
    assert s.number == 3 and g.bids[0] is None
    tick(app, dt=0, click=(306 + 54 * 2 + 10, 240))
    assert s.number == 2
    tick(app, dt=0)
    tick(app, dt=0, click=(490, 360))
    assert g.bids[0] == 2 and g.phase == S.PLAY


def test_blind_nil(app):
    s = table(app)
    g = s.game
    g.totals = [0, 200]
    g.deal()
    g.current = 0
    s.new_hand()
    s.wait, s.age = 0, 9
    s.place()
    assert s.bidding and not s.seen and all(s.sprites[x].goal[3] == 0 for x in g.hands[0]), "face down"
    tick(app, dt=0, keys=[pygame.K_4, pygame.K_0])
    assert s.number is None, "no other bid before looking"
    tick(app, dt=0, click=(590, 326))
    assert s.seen and g.bids[0] is None
    s.place()
    assert all(s.sprites[x].goal[3] == 1 for x in g.hands[0])
    g.looked[0] = False
    tick(app, dt=0)
    tick(app, dt=0, click=(390, 326))
    assert g.bids[0] == 0 and g.blind[0] and "blind nil" in s.toast[0]


def test_playing_cards(app):
    s = table(app)
    g = s.game
    my_turn(s, "AS 5H 9H 3C", ["4H", "KH"])
    tick(app, dt=0, click=spot(s, c("3C")))
    assert len(g.hands[0]) == 4 and "follow with hearts" in s.toast[0]
    tick(app, dt=0)
    tick(app, dt=0, click=spot(s, c("9H")))
    assert c("9H") not in g.hands[0] and g.trick[-1] == (0, c("9H"))
    my_turn(s, "AS 5H 3C", broken=False)
    tick(app, dt=0)
    tick(app, dt=0, click=spot(s, c("AS")))
    assert "not been broken" in s.toast[0] and len(g.hands[0]) == 3
    tick(app, dt=0, keys=[pygame.K_RIGHT])
    assert s.picked == c("5H")
    tick(app, dt=0, keys=[pygame.K_RIGHT])
    tick(app, dt=0, keys=[pygame.K_SPACE])
    assert g.trick == [(0, c("3C"))]


def test_a_trick_is_shown_before_it_goes(app):
    s = table(app)
    g = s.game
    g.hands[1], g.hands[2], g.hands[3] = cards("2D 2C"), cards("3D 3C"), cards("4D 4C")
    my_turn(s, "AD 5H 3S", ["2H", "3H", "4H"])
    tick(app, dt=0, click=spot(s, c("5H")))
    assert g.won[0] == 1 and len(s.shown) == 4 and not s.mine
    settle(app)
    assert not s.shown and "You take the trick." in s.news and s.mine
    for _ in range(60):
        s.update(.05)
    assert not s.swept


def test_my_hand_keeps_its_order(app):
    s = table(app)
    before = s.sorted_hand()
    clubs = [x for x in before if S.suit(x) == S.CLUBS]
    assert clubs
    for x in clubs:
        s.game.hands[0].remove(x)
    assert s.sorted_hand() == [x for x in before if x not in clubs]


def test_a_broken_nil_is_told(app):
    s = table(app)
    my_turn(s, "AD 5H 3S", ["2H", "3H", "4H"])
    s.game.bids[0] = 0
    tick(app, dt=0, click=spot(s, c("5H")))
    assert s.toast[0] == "Your nil is broken!"


@pytest.mark.parametrize("jokers", (False, True))
def test_a_whole_game(app, jokers):
    s, rng = table(app, 5, target=120, level="easy", jokers=jokers), random.Random(5)
    g = s.game
    for step in range(3000):
        settle(app)
        if s.mode == "over":
            tick(app, dt=0)
            if g.winners:
                break
            tick(app, dt=0, keys=[pygame.K_RETURN])
            assert s.mode == "play" and g.phase == S.BID
        elif g.phase == S.BID:
            if g.may_blind(0):
                tick(app, dt=0, keys=[pygame.K_SPACE])
                tick(app, dt=0)
            s.number = AI.choose_bid(g, rng, AI.HARD)
            tick(app, dt=0, keys=[pygame.K_SPACE])
            assert g.bids[0] is not None
        else:
            tick(app, dt=0)
            tick(app, dt=0, click=spot(s, AI.choose(g, rng, AI.HARD)))
    assert g.winners and s.podium and "s_hand" in app.records.best
    assert ("s_win" in app.records.best) == (0 in g.winners)
    s.stage = None
    s.details = True
    tick(app, dt=0)
    s.play_again()
    assert app.scene is not s and app.scene.game.jokers is jokers and app.scene.game.target == 120


def test_my_last_card_plays_itself(app):
    s = table(app)
    my_turn(s, "AD", ["2D"])
    s.update(.05)
    assert s.game.trick[-1] == (0, c("AD"))


@pytest.mark.parametrize("winner", (0, 1))
def test_winning_a_set(app, winner):
    app.settings.token, app.settings.user = "x", "Ann"
    s = table(app, level="medium")
    g = s.game
    g.phase, g.bids, g.won, g.totals = S.PLAY, [4, 3, 3, 3], [4, 3, 3, 3] if winner == 0 else [2, 4, 3, 4], [460, 200] if winner == 0 else [0, 460]
    g.count()
    s.ended()
    assert g.winner == winner and app.settings.owed == ([["Ann", "spades-medium"]] if winner == 0 else [])


def test_an_older_server_is_not_asked_over_and_over(app):
    class Line:
        name, can, sets, skins, pictures, banners, prints, purse, looks = "Ann", ["sets"], None, None, [], None, [], None, {}
        bone, tops, wearing, holding, said = "", [], [], [], []

        def say(self, **msg):
            self.said.append(msg)
    line, cfg = Line(), app.settings
    cfg.owed = [["Ann", "spades-easy"]]
    for _ in range(5):                                      # it answers each time without having it
        line.sets = [], [], []
        app.ui.skins.keep_up(line)
    assert line.said == [{"t": "beat", "game": "spades", "level": "easy"}] and cfg.owed
    line.sets = [], ["spades-easy"], []
    app.ui.skins.keep_up(line)
    assert not cfg.owed


def test_closed_by_the_server_but_not_in_a_trial(app, monkeypatch):
    app.settings.banners["spades"] = ["x", True]
    spades = next(x for x in home.CHOICES if x.key == "spades")
    monkeypatch.setattr(home, "TRIAL", False)
    app.scene.open(spades)
    assert isinstance(app.scene, A.Home) and app.notice[0] == "Spades is coming soon"
    monkeypatch.setattr(home, "TRIAL", True)
    app.scene.open(spades)
    assert isinstance(app.scene, T.SpadesSetup)
