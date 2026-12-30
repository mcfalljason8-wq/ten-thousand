"""The Hold 'Em table, played with clicks and keys."""
import random

import pygame
import pytest

from tenthousand import app as A
from tenthousand import holdem as H
from tenthousand import holdem_ai as AI
from tenthousand import holdem_table as T
from tenthousand.records import shown
from tests.test_holdem import c
from tests.test_net import tick, world  # noqa: F401

FOLD, CALL, RAISE, RIGHT = (98, 733), (273, 733), (478, 733), (829, 733)
KEY = {"fold": pygame.K_f, "check": pygame.K_c, "call": pygame.K_c, "raise": pygame.K_r}


@pytest.fixture
def app(world):  # noqa: F811
    return world()


def table(app, n=3, seed=5, level="easy", **more):
    names = ["Me", "Ruby", "Jack", "Pearl", "Duke", "Hazel"][:n]
    app.scene = T.HoldemTable(app, names, rng=random.Random(seed), level=level, **more)
    return app.scene


def settle(app, check=lambda t: t.mine, limit=6000):
    t = app.scene
    for _ in range(limit):
        if check(t) or t.mode == "over":
            return
        t.update(.05)
    raise AssertionError(f"waited too long: {t.news}")


def test_setup_and_a_game_started_by_mouse(app):
    app.go_holdem()
    tick(app, click=(740, 305))                         # 500 chips each
    tick(app, click=(990, 425))                         # the blinds double every 10
    tick(app, click=(1150, 508))                        # antes
    tick(app, click=(1090, 615))                        # hard
    tick(app, click=(190, 655))                         # one more
    assert app.settings.holdem == {"chips": 500, "rise": 10, "ante": True, "computers": 4, "level": "hard",
                                   "tier": "casual", "buy": 500, "small": 5, "big": 10, "stake": 0, "limit": False}
    tick(app, keys=[pygame.K_RETURN])
    t = app.scene
    assert isinstance(t, T.HoldemTable) and len(t.game.names) == 5 and t.game.ante_now and t.level is AI.HARD
    assert A.Settings().holdem == app.settings.holdem, "kept for the next time"
    tick(app, keys=[pygame.K_ESCAPE])
    assert app.overlay == "menu"
    t.quit_game()
    assert isinstance(app.scene, T.HoldemSetup)


def test_damaged_settings(app):
    app.settings.holdem = {"chips": 3, "rise": "x", "computers": 99, "level": [], "ante": None,
                           "tier": 7, "buy": 100, "small": 500, "big": 250, "stake": "x", "limit": None}
    app.settings.save()
    assert A.Settings().holdem == {"chips": 1000, "rise": 10, "ante": False, "computers": 3, "level": "easy",
                                     "tier": "casual", "buy": 100, "small": 20, "big": 20, "stake": 0, "limit": False}


def test_betting_by_mouse(app):
    t = table(app)
    game = t.game
    tick(app, click=CALL)
    assert game.met == {}, "not while the cards are dealt"
    settle(app)
    assert game.current == 0
    tick(app, dt=0, click=(640, 668))                   # min
    assert t.bet == 40
    tick(app, dt=0, click=(731, 668))                   # half the pot
    assert t.bet == 20 + 50 // 2
    tick(app, dt=0, click=(822, 668))
    assert t.bet == 20 + 50
    tick(app, dt=0, keys=[pygame.K_RIGHT])
    assert t.bet == 80
    app.ui.held = True
    tick(app, dt=0, click=(937, 733))                   # the far end of the slider
    assert t.bet == 1000
    tick(app, dt=0, click=(617, 733))
    assert t.bet == 40
    app.ui.held = False
    tick(app, dt=0, click=(731, 668))
    tick(app, dt=0, click=RAISE)
    assert game.bets[0] == 45 and game.current == 1 and "You raise to 45." in t.news
    tick(app, dt=0, click=CALL)
    assert game.current == 1, "it is not my turn"


def test_fold_check_and_keys(app):
    t = table(app)
    settle(app)
    tick(app, dt=0, keys=[pygame.K_f])
    assert 0 in t.game.folded
    hand = t.game.hand_no
    tick(app, dt=0, click=RIGHT)                        # hurry up
    assert t.fast
    settle(app, lambda t: t.game.phase == H.OVER and t.after > t.reveal)
    tick(app, dt=0, keys=[pygame.K_RETURN])
    assert t.game.hand_no == hand + 1 and not t.fast


def test_folding_needs_a_bet(app):
    t = table(app, 2)
    settle(app)
    tick(app, dt=0, keys=[pygame.K_c])
    t.game.act(H.CHECK)
    t.go_on()
    t.game.act(H.CHECK)
    t.wait = 0
    assert t.mine and not t.game.to_call
    tick(app, dt=0, click=FOLD)
    tick(app, dt=0, keys=[pygame.K_f])
    assert t.mine and not t.game.folded, "checking is free"


@pytest.mark.parametrize("n, seed", [(2, 1), (3, 2), (4, 3), (6, 4), (6, 5)])
def test_whole_games(app, n, seed):
    """A person who thinks like the computer, but plays with keys. Nothing hidden is ever turned up."""
    t = table(app, n, seed, level="medium", ante=seed % 2 == 0)
    game, r, seen = t.game, random.Random(seed), set()
    for i in range(60000):
        if t.mode == "over":
            break
        if t.mine:
            do, to = AI.choose(game, r, AI.MEDIUM)
            if do == H.RAISE:
                t.limits()
                t.bet = to
            before = game.put[0], game.phase
            tick(app, dt=0, keys=[KEY[do]])
            assert not t.mine and (do != H.RAISE or 0 not in game.dealt or t.bet == 0), (do, before)
        elif t.game.phase == H.OVER and t.after > t.reveal and not game.winners and 0 not in game.gone:
            tick(app, dt=0, keys=[pygame.K_SPACE])
        elif i % 9 == 0:
            tick(app, dt=.05)
            up = {card for card, s in t.sprites.items() if s.goal[3] == 1}
            allowed = {*game.board, *(game.hands[0] if 0 in game.live else ())}
            if len(game.live) > 1 and game.showing:
                allowed |= {card for p in game.live for card in game.hands[p]}
            assert up <= allowed
            seen.add(game.phase)
        else:
            t.update(.05)
    assert t.mode == "over" and game.winners and {H.FLOP, H.RIVER} <= seen
    assert sum(game.stacks) == 1000 * n
    for _ in range(3):
        tick(app)
    assert [p.place for p in t.podium.players] == list(range(1, n + 1)) or n > 2


def test_everyone_has_room(app):
    """Plates, cards and bets do not cover each other."""
    for n in range(2, 7):
        t = table(app, n)
        rects = [pygame.Rect(t.BOARD[0], t.BOARD[1], 4 * t.STEP + t.MID, t.MID * T.TALL),
                 *[pygame.Rect(*at, t.SMALL, t.SMALL * T.TALL) for at in (t.DECK, t.MUCK)]]
        for p in range(n):
            (x, y), (bx, by) = t.seat(p)
            top = min(y - t.PLATE[1] / 2, t.cards_of(p)[0][1])
            wide = 214 if p == 0 else t.PLATE[0]
            rects += [pygame.Rect(x - wide / 2, top, wide, y + t.PLATE[1] / 2 + (17 if p else 0) - top), pygame.Rect(bx - 30, by - 34, 60, 54)]
        for i, r in enumerate(rects):
            assert r.collidelist(rects[:i]) < 0, (n, i, r, rects[r.collidelist(rects[:i])])


def test_who_wins_is_told_and_paid(app):
    t = table(app, 3)
    settle(app)
    game = t.game
    game.hands = [c("As Ah"), c("Ks Kh"), c("2s 7h")]
    for do, to in ((H.RAISE, 1000), (H.CALL, 0), (H.FOLD, 0)):
        t.act(do, to)
    while game.phase != H.OVER:
        t.go_on()
        game.board = c("Ad Kd 9c 4s 3h")[:len(game.board)]
    assert t.banner == ["You win 2,020 with three aces"] and game.gone == {1: (1, 1000)}
    assert T.H.best_five(game.hands[0] + game.board) and set(c("As Ah Ad Kd 9c")) == t.shine
    assert t.there(game.stacks[0], ("stack", 0)) == 0, "still on its way"
    settle(app, lambda t: t.after > t.reveal + 1)
    assert t.there(game.stacks[0], ("stack", 0)) == 2020
    best = app.records.best
    assert best["h_pot"]["value"] == 2020 and shown("h_hand", best["h_hand"]["value"]) == "Three of a kind"
    assert best["h_hand"]["detail"] == "A♠ A♥ A♦ K♦ 9♣"


def test_winning_quietly(app):
    t = table(app, 3)
    settle(app)
    for do, to in ((H.RAISE, 60), (H.FOLD, 0), (H.FOLD, 0)):
        t.act(do, to)
    t.go_on()
    assert t.banner == ["You win 50"] and not t.game.values
    assert not t.shown(1) and not t.shown(2) and "h_hand" not in app.records.best


def test_out_and_watching(app):
    t = table(app, 4, level="hard")
    settle(app)
    game = t.game
    game.gone[0], game.stacks[1] = (1, 1000), game.stacks[1] + game.stacks[0] + game.put[0]
    game.stacks[0], game.put[0], game.bets[0] = 0, 0, 0
    game.folded.add(0)
    game.turn_after(0)
    settle(app, lambda t: game.hand_no == 3)            # goes on by itself
    assert 0 not in game.dealt and "You are out" in t.hint()
    tick(app, dt=0, click=RIGHT)                        # see who wins
    assert t.mode == "over" and game.winners != [0] and sum(game.stacks) == 4000
    tick(app, click=(600, 300))
    assert t.podium.players[-1].name == "You" and t.podium.players[-1].score == "hand 1"
    assert "h_level" not in app.records.best
    tick(app, click=(330, 750))                         # the last hand
    assert t.podium is None
    tick(app)
    tick(app, click=RIGHT)
    assert t.podium
    tick(app, click=(1100, 750))
    assert app.scene is not t and app.scene.game.hand_no == 1, "play again"


def test_records_of_a_won_game(app):
    t = table(app, 2, level="medium")
    settle(app)
    t.game.hands = [c("As Ah"), c("2s 7h")]
    t.act(H.RAISE, 1000)
    t.act(H.CALL)
    while t.game.phase != H.OVER:
        t.go_on()
        t.game.board = c("Ad Kd 9c 4s 3h")[:len(t.game.board)]
    got = {k: shown(k, app.records.value(k)) for k in app.records.best}
    assert got == {"h_level": "Medium", "h_hand": "Three of a kind", "h_pot": "2,000", "h_row": "1 hand", "h_quick": "1 hand",
                   "h_beaten": "1", "h_low": "1,000"}
    app.show_records()
    assert app.book == "holdem"
    tick(app)


def test_hands_as_numbers():
    rng, last = random.Random(2), None
    hands = sorted((H.strength(rng.sample(range(52), 7)) for _ in range(300)))
    assert [T.hand_words(T.hand_number(v)) for v in hands] == list(map(H.describe, hands))
    assert [T.hand_number(v) for v in hands] == sorted(T.hand_number(v) for v in hands)
    assert shown("h_hand", T.hand_number(H.strength(c("Ts Js Qs Ks As")))) == "Royal flush"
    assert shown("h_hand", T.hand_number(H.strength(c("9s Ts Js Qs Ks")))) == "Straight flush"


def test_rules_page(app):
    app.go_holdem()
    tick(app, click=(480, 747))
    assert app.overlay == "scoring"
    tick(app)
    tick(app, keys=[pygame.K_ESCAPE])
    assert app.overlay is None
