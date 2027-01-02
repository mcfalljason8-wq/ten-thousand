"""Pictures of the games on the first screen that come from the server, and games that are still to come."""
import io
import os
import random

import pygame
import pytest

from tenthousand import app as A
from tenthousand import mobile as M
from tenthousand import net
from tenthousand import server as S
from tests.test_mobile import Touch
from tests.test_net import enter, place, tick, until, world  # noqa: F401
from tests.test_server import CODE, Clock, Guest


def banner(color=(200, 20, 20), size=(640, 360), kind="jpg"):
    s, out = pygame.Surface(size), io.BytesIO()
    s.fill(color)
    pygame.image.save(s, out, "x." + kind)
    return out.getvalue()


def put(folder, name, data, when):
    folder.mkdir(exist_ok=True)
    (folder / name).write_bytes(data)
    os.utime(folder / name, (when, when))


def test_what_is_a_banner():
    for kind in ("jpg", "png"):
        assert net.size_of(banner(kind=kind)) == (640, 360) and net.read_banner(banner(kind=kind))
    for wrong in (banner(size=(360, 640)), banner(size=(160, 90)), b"", b"\xff\xd8", b"\xff\xd8\xff\xe0\0\0" * 9, b"x" * 800_000):
        assert net.read_banner(wrong) is None


def test_the_folder(tmp_path):
    folder = tmp_path / "banners"
    banners = S.Banners(folder)
    assert banners.all == {} and not banners.look(), "there is no folder"
    put(folder, "Spades (Coming Soon) Banner.jpg", banner(), 100)
    put(folder, "Spades Banner.jpg", banner((1, 2, 3)), 200)
    put(folder, "10,000 Banner.png", banner(kind="png"), 100)
    put(folder, "Texas Hold'em Banner.jpg", banner((9, 9, 9)), 100)
    put(folder, "Texas Hold'em Banner 2.jpg", banner((80, 9, 9)), 200)
    put(folder, "Chess Banner.jpg", banner(), 100)
    put(folder, "DreadKin Banner.jpg", b"half of it", 100)
    put(folder, "notes.txt", b"x", 100)
    assert banners.look() and not banners.look()
    assert {k: soon for k, (_, soon, _) in banners.all.items()} == {"spades": True, "dice": False, "holdem": False}
    assert banners.all["holdem"][2] == banner((80, 9, 9)), "the newest"
    (folder / "Spades (Coming Soon) Banner.jpg").unlink()
    assert banners.look() and banners.all["spades"][1:] == (False, banner((1, 2, 3)))
    put(folder, "DreadKin Banner.jpg", banner(), 101)
    assert not banners.look(), "that one is wider"
    put(folder, "DreadKin Banner.jpg", banner(size=(960, 320)), 102)
    assert banners.look() and "dreadkin" in banners.all
    put(folder, "Rummy Banner.jpg", banner(size=(960, 320)), 102)
    assert not banners.look(), "and only that one"


def test_who_is_told(tmp_path):
    put(tmp_path / "banners", "Rummy.jpg", banner(), 100)
    server = S.Server(CODE, Clock(), random.Random(5), banners=tmp_path / "banners")
    old, ann = Guest(server, "Old"), Guest(server, "Ann")
    ann.person.can.add("banners")
    put(tmp_path / "banners", "DreadKin (coming soon).jpg", banner(size=(960, 320)), 100)
    server.check_skins()
    assert old.last("banners") is None
    assert {k: soon for k, (_, soon) in ann.last("banners")["all"].items()} == {"rummy": False, "dreadkin": True}
    for wrong in ("x", None, [], {}):
        ann.say(t="banner", id=wrong)
    assert ann.last("banner") is None
    ann.say(t="banner", id="dreadkin")
    assert ann.last("banner")["id"] == "dreadkin"


@pytest.mark.parametrize("phone", [False, True])
def test_on_the_first_screen(world, place, tmp_path, monkeypatch, phone):  # noqa: F811
    monkeypatch.setattr(A, "settings_path", lambda: tmp_path / "data" / "settings.json")
    monkeypatch.setattr("tenthousand.home.TRIAL", False)
    folder = tmp_path / "banners"
    place.server.banners = S.Banners(folder)
    a = Touch().phone if phone else world()
    a.ui.resize(pygame.display.set_mode((640, 400))) if not phone else None

    def shown(game):
        """The color in the middle of its tile, or what the phone is told to show."""
        if phone:
            a.ui.out = []
        tick(a, dt=.01)
        if phone:
            return next(line.split("\t")[8] for line in a.ui.out if line.startswith("N\t") and line.split("\t")[6] == game)
        x, y, w, h = next(r for c, r in a.scene.tiles() if c.key == game)
        return tuple(v // 50 for v in a.ui.screen.get_at(a.ui.rect((x + w / 2, y + h / 2, 1, 1)).topleft)[:3])

    def choose(game):
        x, y, w, h = next(r for c, r in a.scene.tiles() if c.key == game)
        tick(a, click=(x + w / 2, y + h / 2))

    choose("dreadkin")
    assert a.notice[0] == "DreadKin is coming soon" and isinstance(a.scene, A.Home), "it does not exist yet"
    ours = shown("rummy")
    enter(a, place, "Ann")
    until(lambda: a.line and a.line.on, a)
    a.go_home()
    put(folder, "Rummy (Coming Soon).png", banner((250, 0, 0), kind="png"), 100)
    until(lambda: a.ui.skins.soon("rummy") and a.ui.skins.banner("rummy"), a)
    assert shown("rummy") == ("banner-rummy" if phone else (4, 0, 0))
    a.notice = None
    choose("rummy")
    assert isinstance(a.scene, A.Home) and "Rummy is coming soon" in a.notice[0]
    assert A.Settings().banners["rummy"][1] is True
    wide = banner((0, 250, 0), (960, 320))
    put(folder, "DreadKin (Coming Soon) Banner.jpg", wide, 100)
    until(lambda: a.ui.skins.banner("dreadkin"), a)
    assert shown("dreadkin") == ("banner-dreadkin" if phone else (0, 4, 0)) and a.settings.banners["dreadkin"] == [net.read_banner(wide, "dreadkin"), True]
    (folder / "DreadKin (Coming Soon) Banner.jpg").unlink()
    # Another picture, and then it goes live
    put(folder, "Rummy (Coming Soon).png", banner((0, 0, 250), kind="png"), 200)
    until(lambda: a.ui.skins.banner("rummy") and a.settings.banners["rummy"][0] == net.read_banner(banner((0, 0, 250), kind="png")), a)
    assert shown("rummy") == ("banner-rummy" if phone else (0, 0, 4))
    (folder / "Rummy (Coming Soon).png").rename(folder / "Rummy.png")
    until(lambda: not a.ui.skins.soon("rummy"), a)
    a.hang_up()
    assert shown("rummy") == ("banner-rummy" if phone else (0, 0, 4)), "it stays without a connection"
    a.go_online()
    (folder / "Rummy.png").unlink()
    until(lambda: a.line.on and not a.settings.banners, a)
    assert shown("rummy") == ours
    choose("rummy")
    assert isinstance(a.scene, M.RummySetup if phone else A.RummySetup)
