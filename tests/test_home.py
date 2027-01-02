"""The first screen: choosing a game, by mouse, keys and finger."""
import pygame
import pytest

from tenthousand import app as A
from tenthousand import home
from tenthousand import mobile as M
from tenthousand import net
from tenthousand import domino_table as DT
from tenthousand import spades_table as ST
from tenthousand import holdem_table as HT
from tenthousand import rummy_table as T
from tenthousand.lobby import Lobby
from tests.test_mobile import Touch, Wire, touch  # noqa: F401
from tests.test_net import enter, place, tick, until, world  # noqa: F401


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return A.App((640, 400))


def test_every_game_opens_and_comes_back(app):
    screens = {"dice": A.Setup, "rummy": T.RummySetup, "holdem": HT.HoldemSetup, "domino": DT.DominoSetup, "spades": ST.SpadesSetup}
    assert isinstance(app.scene, A.Home) and set(screens) == {c.key for c in home.CHOICES if c.go}
    for i, (choice, (x, y, w, h)) in enumerate(list(app.scene.tiles())):
        if not choice.go:                       # coming soon
            for how in ({"click": (x + w / 2, y + h / 2)}, {"keys": [pygame.K_1 + i]}):
                tick(app, **how)
                assert isinstance(app.scene, A.Home)
            continue
        for how in ({"click": (x + w / 2, y + h / 2)}, {"keys": [pygame.K_1 + i]}):
            tick(app, **how)
            assert isinstance(app.scene, screens[choice.key])
            tick(app, keys=[pygame.K_ESCAPE])
            assert isinstance(app.scene, A.Home)


def test_the_way_online(app):
    tick(app, click=(1070, 650))
    assert isinstance(app.scene, Lobby)
    tick(app, keys=[pygame.K_ESCAPE])
    assert isinstance(app.scene, A.Home)
    for go, game in ((app.go_setup, "dice"), (app.go_rummy, "rummy")):      # and from each game, which is then suggested there
        go()
        tick(app, click=(320, 746))
        assert isinstance(app.scene, Lobby) and app.settings.game == game
        app.go_home()


def test_who_is_online(app):
    assert "others" in app.scene.status
    line = app.line = Wire()
    line.on = line.been_on = True
    assert app.scene.status.startswith("Online now: 00W")
    tick(app)
    line.people = []
    assert app.scene.status == "Nobody else is online right now."
    line.on = False
    assert "Still trying" in app.scene.status
    app.line = None


def test_sound_window_and_quit(app):
    tick(app, click=(138, 750))
    assert not app.settings.sound and not A.Settings().sound
    tick(app, click=(1160, 750))
    assert not app.running


@pytest.mark.parametrize("wide", [False, True])
@pytest.mark.parametrize("n", range(1, 7))
def test_room_for_more_games(app, touch, monkeypatch, n, wide):  # noqa: F811
    more = [home.CHOICES[i % 2]._replace(name=f"Game {i}") for i in range(n)]
    if wide:
        more[-1] = home.CHOICES[-1]
    monkeypatch.setattr(home, "CHOICES", more)
    app._backdrops.clear()
    tick(app)
    phone = M.Home(touch.phone)
    for touch.size in ((1080, 2340), (720, 1280)):
        touch.phone.scene = phone
        touch.go()
        for tiles, right, bottom in ((app.scene.tiles(), 1222, 576), (phone.tiles(), 700, touch.phone.ui.H - 312)):
            rects = [pygame.Rect(*map(round, r)) for _, r in tiles]
            assert len(rects) == n and all(r.right <= right + 1 and r.bottom <= bottom + 1 and r.h > 100 for r in rects)
            assert all(r.collidelist(rects[:i]) < 0 for i, r in enumerate(rects))
            assert all(abs(r.w / r.h - (3 if wide and r is rects[-1] else home.SHAPE)) < .04 for r in rects), "nothing is squeezed"


def test_by_finger(touch):  # noqa: F811
    phone = touch.phone
    phone.go_home()
    touch.tap("DreadKin")
    assert isinstance(phone.scene, M.Home), "coming soon"
    touch.tap("10,000")
    assert isinstance(phone.scene, M.Setup)
    touch.go(1, "back")
    touch.tap("Rummy")
    assert isinstance(phone.scene, M.RummySetup)
    touch.go(1, "back")
    touch.tap("Sound: on")
    assert not phone.settings.sound
    touch.tap("Play online")
    assert isinstance(phone.scene, M.OnlineLobby)
    touch.go(1, "back")
    assert isinstance(phone.scene, M.Home)
    left = len(touch.platform.log)
    touch.go(1, "back")
    assert len(touch.platform.log) == left + 1, "Back on the first screen leaves the app"


def test_every_banner_is_there():
    for choice in home.CHOICES:
        art = pygame.image.load(str(home.ASSETS / f"banner-{choice.key}.jpg"))
        assert abs(art.get_width() / art.get_height() - net.WIDE.get(choice.key, home.SHAPE)) < .01
