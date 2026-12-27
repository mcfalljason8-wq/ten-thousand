"""Plays the real interface with no window: clicks, keys, and a whole game."""
import os
import random

os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
import pygame
import pytest

from tenthousand import app as A
from tenthousand.rules import Rules


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    random.seed(1)
    return A.App((320, 200))


def step(app, n=1, click=None, keys=(), typed="", dt=.05):
    for i in range(n):
        first = i == 0
        app.ui.click = click if first else None
        app.ui.mouse = click if first and click else (-1, -1)
        app.ui.keys = list(keys) if first else []
        app.ui.typed = typed if first else ""
        app.frame(dt)


def test_setup_edits_and_remembers(app):
    step(app, click=(200, 270))
    for _ in range(8):
        step(app, keys=[pygame.K_BACKSPACE])
    step(app, keys=[pygame.K_b], typed="Bob")
    assert isinstance(app.scene, A.Setup), "typing a b must not start the game"
    step(app, click=(180, 396))         # add player
    step(app, click=(1150, 214))        # house rules on
    step(app, click=(1150, 280))        # full house off
    step(app, click=(1085, 604))        # opening score up
    step(app, keys=[pygame.K_RETURN])
    assert isinstance(app.scene, A.Table)
    again = A.Settings()
    assert again.players == [A.seat("Bob"), A.seat("Computer", True), A.seat("Player 3")]
    assert again.rules == Rules(house=True, full_house=False, opening_score=550)


@pytest.mark.parametrize("house,seats", [(False, 2), (True, 6)])
def test_whole_game(app, house, seats):
    app.settings.rules = Rules(house=house)
    app.settings.players = [A.seat(f"P{i}", i % 2 == 1) for i in range(seats)]
    table = app.scene = A.Table(app)
    table.game.rng = random.Random(seats)
    for _ in range(60_000):
        if table.mode == "over":
            break
        keys = []
        if table.mode == "off_wait" or table.human and table.mode == "ready":
            keys = [pygame.K_SPACE]
        elif table.human and table.mode == "choose":
            for d in table.game.active:             # what is drawn is what was rolled
                assert A.dice3d.FACE_UP[table.game.values[d]][2] == pytest.approx(table.dice[d].r[2])
            step(app, keys=[pygame.K_a])
            game = table.game
            points = game.turn_points + game.score_of(table.selected).points
            keys = [pygame.K_RETURN if points >= 500 else pygame.K_SPACE]
        step(app, keys=keys)
    assert table.mode == "over" and table.game.leader_total >= 10_000
    step(app, 5)
    step(app, keys=[pygame.K_RETURN])   # play again
    assert isinstance(app.scene, A.Table) and app.scene is not table


def turn(app, rolls, **rules):
    """Two people; the first has just thrown the given dice."""
    app.settings.rules = Rules(**rules)
    app.settings.players = [A.seat("A", body=(178, 32, 38)), A.seat("B")]
    t = app.scene = A.Table(app)
    t.game.set_first(0)
    t.start_turn()
    dice = iter(rolls)
    t.game.rng = type("R", (), {"randint": lambda *_: next(dice)})()
    step(app, keys=[pygame.K_SPACE])
    while t.mode != "choose":
        step(app)
    return t


def test_clicking_dice_selects_sets(app):
    t = turn(app, [3, 3, 3, 1, 2, 6])
    step(app, click=t.dice[0].pos)
    assert t.selected == {0, 1, 2}
    step(app, click=t.dice[3].pos)
    assert t.game.score_of(t.selected).points == 400
    step(app, click=t.dice[1].pos)
    assert t.selected == {3}
    step(app, click=t.dice[4].pos)      # a lone 2 blocks rolling and banking
    step(app, keys=[pygame.K_SPACE])
    step(app, keys=[pygame.K_RETURN])
    assert t.mode == "choose" and t.game.turn_points == 0


def test_escape_pauses(app):
    app.scene = A.Table(app)
    step(app, keys=[pygame.K_ESCAPE])
    assert app.overlay == "menu"
    step(app, keys=[pygame.K_SPACE])
    assert app.scene.mode == "off_wait"
    step(app, keys=[pygame.K_ESCAPE])
    assert app.overlay is None


def test_controller_support_stays_off(app):
    assert not pygame.joystick.get_init()


def test_chasing_a_straight(app):
    t = turn(app, [1, 2, 3, 3, 4, 5, 6], house=True)
    assert t.dice[0].paint[0] == (178, 32, 38)
    step(app, click=(445, 107))         # the button over the empty rail
    assert t.mode == "busy"
    while t.mode != "choose":
        step(app)
    assert t.selected == set(range(6))
    step(app, keys=[pygame.K_RETURN])
    assert t.game.players[0].total == 1500


def test_missing_the_straight_busts(app):
    t = turn(app, [1, 2, 3, 3, 4, 5, 1], house=True)
    step(app, keys=[pygame.K_s])
    while t.mode != "bust":
        step(app)
    assert t.banner[1] == "Needed a 6"
    while t.seat == 0:
        step(app)
    assert t.game.players[0].history == [None]


def test_dice_colors(app):
    step(app, click=(331, 270))
    assert app.overlay == "dice"
    step(app, click=(705, 290))                 # white is still readable with dark pips
    you = app.settings.players[0]
    assert you[2:] == [(255, 255, 255), A.dice3d.PIP]
    step(app, click=(779, 290))                 # black body: pips flip to ivory
    assert you[2:] == [(32, 30, 36), A.dice3d.IVORY]
    step(app, click=(870, 228))                 # pips
    step(app, click=(853, 290 + 0))             # red pips
    assert you[3] == (178, 32, 38)
    step(app, click=(706, 404))                 # hue slider, far left
    step(app, click=(958, 450))                 # full strength
    step(app, click=(958, 496))                 # full brightness
    assert you[3] == (255, 0, 0)
    step(app, click=(400, 627))                 # everyone
    assert app.settings.players[1][2:] == you[2:]
    step(app, keys=[pygame.K_ESCAPE])
    assert app.overlay is None and A.Settings().players == app.settings.players


def test_settings_saved_before_dice_colors_still_load(app):
    A.settings_path().parent.mkdir(exist_ok=True)
    A.settings_path().write_text(
        '{"players": [["Ann", false], ["Bo", true]], "rules": {"house": true, "big_ones": true}, "sound": false}')
    old = A.Settings()
    assert old.players == [A.seat("Ann"), A.seat("Bo", True)] and old.rules.house and not old.sound


def test_color_sliders_drag(app):
    step(app, click=(331, 270))
    step(app, click=(853, 290))                 # red
    app.ui.held = True
    step(app, click=(706, 404))
    app.ui.click, app.ui.mouse = None, (832, 700)   # still held, pointer has drifted off
    app.frame(.05)
    assert app.scene.hsv[0] == .5
    app.ui.held, app.ui.mouse = False, (958, 404)
    app.frame(.05)
    assert app.scene.hsv[0] == .5
