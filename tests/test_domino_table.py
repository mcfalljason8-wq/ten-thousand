"""The Dominoes table, played with clicks, keys and by dragging."""
import random

import pygame
import pytest

from tests.test_net import tick, world  # noqa: F401
from tests.test_domino import t
from tenthousand import app as A
from tenthousand import domino as D
from tenthousand import domino_ai as AI
from tenthousand import domino_table as T


@pytest.fixture
def app(world):  # noqa: F811
    return world()


def table(app, kind="draw", n=2, seed=1, **more):
    app.scene = T.DominoTable(app, ["Ann", "Ruby", "Jack", "Pearl", "Duke"][:n], kind=kind, rng=random.Random(seed), **more)
    return app.scene


def settle(app, check=lambda s: s.mine, limit=4000):
    s = app.scene
    for _ in range(limit):
        if s.mode == "over" or check(s):
            return
        s.update(.05)
    raise AssertionError(f"waited too long: {s.news}")


def set_up(s, mine, theirs, yard=()):
    """I start with these tiles."""
    g = s.game
    g.hands, g.yard, g.current, g.starter = [[t(*x) for x in mine], [t(*x) for x in theirs]], [t(*x) for x in yard], 0, 0
    g.opener = max(x for x in g.hands[0] if D.is_double(x))
    s.wait, s.age, s.dealing = 0, 9, []
    s.place()
    for bone in s.sprites.values():
        bone.arrive()


def spot(s, tile):
    return next((x, y) for k, x, y, _ in s.hand_spots() if k == tile)


def my_move(app, rng):
    s, g = app.scene, app.scene.game
    move, before = AI.choose(g, rng, AI.HARD), (len(g.yard), g.last, g.current)
    if move:
        tile, side = move
        tick(app, dt=0, click=spot(s, tile))
        assert s.picked == tile
        tick(app, dt=0)                                     # the button is up again
        x, y = next((x, y) for k, x, y, *_ in s.targets() if k == side)
        tick(app, dt=0, click=(x, y))
        assert g.last == tile
    elif g.can_draw:
        if rng.random() < .5:
            tick(app, dt=0, keys=[pygame.K_SPACE])
        else:
            i = rng.randrange(len(g.yard))
            tile, x, y, _ = s.yard_spots()[i]
            tick(app, dt=0, click=(x, y))
            assert tile in g.hands[0]
        assert len(g.yard) == before[0] - 1
    else:
        assert s.main_button()[0] == "Knock"
        tick(app, dt=0, click=(1100, 527))
        assert g.phase == D.OVER or g.current != 0 or len(g.names) == 1


@pytest.mark.parametrize("kind, n, more", [("draw", 2, {}), ("block", 5, {}), ("cross", 3, {}), ("fives", 4, {"partners": True}),
                                           ("threes", 2, {"muggins": True}), ("fives", 3, {"level": "hard"})])
def test_whole_games(app, kind, n, more):
    s, rng = table(app, kind, n, target=60, **more), random.Random(3)
    for _ in range(3000):
        settle(app)
        g = s.game
        if s.mode == "over":
            tick(app)
            if g.winners:
                break
            tick(app, keys=[pygame.K_RETURN])
            assert s.mode == "play" and g.phase == D.PLAY
            continue
        my_move(app, rng)
        if g.muggins and g.called:
            had = g.totals[0]
            tick(app, dt=0, keys=[pygame.K_c])
            assert g.totals[0] > had
    assert g.winners and s.podium
    tick(app, keys=[pygame.K_RETURN])
    assert isinstance(app.scene, T.DominoTable) and app.scene is not s and app.scene.game.totals == [0] * n


def test_everything_always_fits_on_the_table():
    rng = random.Random(4)
    x0, y0, w, h = T.BOARD
    for k in range(80):
        kind = list(D.KINDS)[k % 5]
        g = D.Dominoes("ab", 100, kind, rng=rng)
        while g.phase == D.PLAY:
            moves = g.moves()
            if not moves:
                g.draw() if g.can_draw else g.knock()
                continue
            g.play(*(rng.choice(moves) if k % 3 else moves[-1]))
            four = g.spinner is not None
            args = g.line, g.up, g.down, g.at(g.spinner) if four else g.root, four
            size, where = T.lay(*args, (w, h))
            assert set(where) == {p[0] for p in (*g.line, *g.up, *g.down)} and size > T.SIZES[-1]
            boxes = []
            for tile, (x, y, turn) in where.items():
                a, b = (size, size / 2) if turn % 180 else (size / 2, size)
                assert abs(x) + a <= w / 2 + 1 and abs(y) + b <= h / 2 + 1
                assert all(abs(x - x2) >= a + a2 - 1 or abs(y - y2) >= b + b2 - 1 for x2, y2, a2, b2 in boxes)
                boxes.append((x, y, a, b))


def halves(tile, x, y, turn, size):
    """[(number, x, y)] of the two halves as they are painted. A double is touched at its middle."""
    if D.is_double(tile):
        return [(D.TILES[tile][0], x, y)]
    dx, dy = {0: (0, -1), 90: (-1, 0), 180: (0, 1), 270: (1, 0)}[turn % 360]        # where the lower number is
    a, b = D.TILES[tile]
    return [(a, x + dx * size / 2, y + dy * size / 2), (b, x - dx * size / 2, y - dy * size / 2)]


def test_touching_halves_match():
    rng = random.Random(6)
    for k in range(60):
        g = D.Dominoes("abc", 100, list(D.KINDS)[k % 5], rng=rng)
        while g.phase == D.PLAY:
            moves = g.moves()
            g.play(*rng.choice(moves)) if moves else g.draw() if g.can_draw else g.knock()
        if not g.line:
            continue
        four = g.spinner is not None
        middle = g.at(g.spinner) if four else g.root
        size, where = T.lay(g.line, g.up, g.down, middle, four, T.BOARD[2:])
        chains = [[p[0] for p in g.line], [g.spinner, *(p[0] for p in g.up)], [g.spinner, *(p[0] for p in g.down)]]
        for chain in chains[:3 if four else 1]:
            for one, two in zip(chain, chain[1:]):
                pairs = [((x - x2) ** 2 + (y - y2) ** 2, n, m) for n, x, y in halves(one, *where[one], size)
                         for m, x2, y2 in halves(two, *where[two], size)]
                far, n, m = min(pairs)
                assert n == m and far < (1.6 * size) ** 2, (g.kind, one, two)


def test_dragging(app, monkeypatch):
    s = table(app)
    set_up(s, [(6, 6), (6, 1), (3, 3)], [(5, 5), (5, 4), (4, 4)], [(0, 0)])
    s.act_play(t(6, 6), D.RIGHT)
    s.game.current, s.wait = 0, 0
    tile = t(6, 1)
    at = {side: (x, y) for side, x, y, *_ in ([setattr(s, "picked", tile)] and s.targets())}
    s.picked = None
    ui = app.ui

    def frame(mouse, held, click=None):
        ui.mouse, ui.held, ui.click, ui.keys, ui.typed, ui.hot = mouse, held, click, [], "", False
        app.frame(0)
    start = spot(s, tile)
    frame(start, True, start)
    assert s.picked == tile and s.drag == tile
    frame((start[0] + 60, start[1] - 100), True)
    assert (s.sprites[tile].x, s.sprites[tile].y) == (start[0] + 60, start[1] - 100)
    frame((200, 200), False)                                # dropped nowhere: back into the hand
    assert s.drag is None and tile in s.game.hands[0]
    start = spot(s, tile)
    s.picked = None
    frame(start, True, start)
    x, y = at[D.LEFT]
    frame((x + 20, y - 15), True)
    frame((x + 20, y - 15), False)
    assert s.game.last == tile and s.game.line[0][0] == tile


def test_clicks_that_do_nothing(app):
    s = table(app)
    set_up(s, [(6, 6), (6, 1), (3, 3)], [(5, 5), (5, 4), (4, 4)], [(0, 0)])
    tick(app, dt=0, click=spot(s, t(3, 3)))
    assert s.picked is None and "has to start" in s.toast[0]
    tick(app, dt=0, click=(T.YARD[0] + 5, T.YARD[1] + 10))
    assert len(s.game.yard) == 1                            # I can play, so I may not draw
    tick(app, dt=0, click=spot(s, t(6, 6)))
    tick(app, dt=0)
    tick(app, dt=0, click=spot(s, t(6, 6)))                 # twice plays it, as there is only one place
    assert s.game.last == t(6, 6)


def test_muggins(app):
    s = table(app, "fives", muggins=True)
    set_up(s, [(5, 5), (6, 1), (3, 3)], [(5, 0), (5, 4), (4, 4)], [(0, 0), (1, 1), (2, 2)])
    tick(app, dt=0, keys=[pygame.K_c])
    assert "nothing to count" in s.toast[0]
    s.act_play(t(5, 5), D.RIGHT)
    assert s.game.totals == [0, 0]
    tick(app, dt=0, click=(1100, 586))
    assert s.game.totals == [10, 0]
    s.game.totals = [0, 0]
    s.game.current = 0
    s.game.called, s.callers = [0, 10], []                  # this time I forget, and the computer notices
    s.game.hands[0].append(t(5, 1))
    s.game.current = 1
    s.level = AI.LEVELS["hard"]
    s.rng = random.Random(1)
    s.act_play(t(5, 0), D.LEFT)
    for _ in range(100):
        s.update(.05)
        if s.game.totals[1] == 20:
            break
    assert s.game.totals == [0, 20] and any("muggins" in line for line in s.news)


def test_setup(app):
    app.go_domino()
    s, cfg = app.scene, app.settings.domino
    for _ in range(6):
        tick(app, click=(190, 655))
    assert len(s.players) == 4 and cfg["computers"] == 3    # All Fives is for four at most
    tick(app, click=(925, 262))
    assert cfg["kind"] == "block"
    tick(app, click=(190, 655))
    assert len(s.players) == 5
    tick(app, click=(800, 310))
    assert cfg["kind"] == "fives" and len(s.players) == 4
    tick(app, click=(1150, 614))
    tick(app, click=(1150, 652))
    assert cfg["partners"] and cfg["muggins"] and s.role(2) == "your partner"
    app.settings.save()
    assert A.Settings().domino == cfg
    tick(app, click=(1100, 746))
    assert isinstance(app.scene, T.DominoTable) and app.scene.game.partners and app.scene.game.muggins


def test_colors(app):
    app.go_domino()
    s, cfg = app.scene, app.settings
    dice = [list(p) for p in cfg.players]
    tick(app, click=(420, 268))
    assert app.overlay == "dice" and s.part == 2
    tick(app, click=(600 + 74 * 2 + 20, 290))               # black tiles get light pips
    assert cfg.tiles[2] == A.SWATCHES[2] and A.contrast(*cfg.tiles[2:4]) > 2.5
    tick(app, click=(900, 228))
    assert s.part == 4
    tick(app, click=(620, 344))
    assert cfg.tiles[4] == A.SWATCHES[5] and cfg.players == dice
    tick(app, click=(860, 627))
    assert app.overlay is None and A.Settings().tiles == cfg.tiles
    assert table(app).bones.paint == cfg.tiles[2:] and s.painted is cfg.tiles
    app.go_home()
    tick(app)
    app.go_domino()
    tick(app, click=(420, 268))
    tick(app, click=(600, 627))
    assert cfg.tiles[2:] == list(T.CLASSIC)


def test_the_shuffle_is_heard_when_it_is_seen(app, monkeypatch):
    monkeypatch.setattr(A.App, "SHOW", True)
    heard = []
    monkeypatch.setattr(app.sounds, "play", lambda name, volume=1: heard.append(name))
    app.go_domino()
    app.scene.start(app.scene.players)
    for _ in range(20):
        tick(app, dt=.05)
    assert app.intro and "bones" not in heard and app.scene.age == 0
    tick(app, keys=[pygame.K_SPACE])                        # skips the show
    for _ in range(3):
        tick(app, dt=.05)
    assert not app.intro and heard.count("bones") == 1 and 0 < app.scene.age < .5
    app.scene.next_hand()
    for _ in range(3):
        tick(app, dt=.05)
    assert heard.count("bones") == 2


def test_records(app):
    s = table(app, "fives", target=20)
    set_up(s, [(5, 5), (6, 1)], [(5, 4), (4, 4)], [(0, 0), (1, 1), (2, 2)])
    s.game.totals = [10, 5]
    s.act_play(t(5, 5), D.RIGHT)
    best = app.records.best
    assert s.game.winners == [0] and best["d_play"]["value"] == 10 and best["d_margin"]["value"] == 15 and best["d_level"]["value"] == 1
    app.show_records()
    tick(app)
    assert app.book == "domino"
