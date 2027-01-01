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
    a = A.App((320, 200))
    a.go_setup()
    return a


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
    step(app, click=(1150, 300))        # house rules on
    step(app, click=(1150, 354))        # full house off
    step(app, click=(1085, 618))        # opening score up
    step(app, click=(1130, 214))        # hard computers
    step(app, keys=[pygame.K_RETURN])
    assert isinstance(app.scene, A.Table)
    again = A.Settings()
    assert again.players == [A.seat("Bob"), A.seat("Computer", True), A.seat("Player 3")]
    assert again.rules == Rules(house=True, full_house=False, opening_score=550)
    assert again.rules.level == "hard"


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


def fixed(*rolls):
    dice = iter(rolls)
    return type("R", (), {"randint": lambda *_: next(dice)})()


def test_everyone_throws_their_own_die(app):
    app.settings.players = [A.seat("Ann"), A.seat("Bot", True), A.seat("Bo")]
    t = app.scene = A.Table(app)
    t.game.rng = fixed(4, 6, 6, 2, 3)
    step(app, 40)
    assert t.thrower == 0 and not t.thrown and t.off_say() == ("Ann, roll your die", True)
    step(app, click=(750, 718))
    assert t.thrown == {0: 4} and t.thrower is None, "then the computer, by itself"
    step(app, 20)
    assert t.thrown == {0: 4, 1: 6} and t.thrower == 2 and t.step == 0
    step(app, keys=[pygame.K_SPACE])
    while t.mode != "off_wait" or t.thrown:
        step(app)
    assert t.contenders == [1, 2] and t.dice[0].dim and not t.dice[1].dim, "a tie: those two again"
    step(app, 30)
    assert t.thrown == {1: 2} and t.off_say()[0] == "Bo, roll your die"
    step(app, keys=[pygame.K_SPACE])
    while t.seat is None:
        step(app)
    assert t.seat == 2 and t.mode == "ready"


def hold(app, *path, dt=.03):
    """Press at the first point, go along the others and let go at the last."""
    ui = app.ui
    ui.held = True
    step(app, click=path[0], dt=dt)
    for pos in path[1:]:
        ui.click, ui.keys, ui.mouse = None, [], pos
        app.frame(dt)
    ui.held = False
    ui.mouse = path[-1]
    app.frame(dt)


SHAKE = [(400 + 90 * (i % 2), 330 + 5 * i) for i in range(9)]


def test_shaking_with_the_mouse(app):
    app.settings.players = [A.seat("Ann"), A.seat("Bo")]
    t = app.scene = A.Table(app)
    t.game.rng = fixed(5, 2, 1, 2, 3, 3, 4, 6, 2, 2, 3, 4, 6, 1, 1, 1, 1, 1, 1)
    hold(app, *SHAKE)                   # in the roll-off
    assert t.thrown == {0: 5} and t.hand is None
    hold(app, *SHAKE[:3])
    assert t.thrown == {0: 5} and t.hand is None, "hardly moved: put back"
    hold(app, *SHAKE)
    while t.mode != "ready":
        step(app)
    assert t.seat == 0
    app.ui.held = True
    step(app, click=SHAKE[0])
    assert t.hand and t.hand.which == list(range(6)) and t.step == 1
    app.ui.mouse, app.ui.click = SHAKE[1], None
    app.frame(.03)
    assert t.hand.moved > 80 and t.hand.force > .2
    app.overlay = "menu"
    app.frame(.03)
    assert t.hand is None, "the menu puts them down"
    app.overlay = None
    hold(app, *SHAKE)
    assert t.mode == "rolling" and t.step == 2 and abs(t.dice[0].throw.start[0] - SHAKE[-1][0]) < 150
    while t.mode != "choose":
        step(app)
    hold(app, *SHAKE)
    assert t.step == 2, "nothing chosen yet"
    t.pick(0)
    step(app)
    spot = next((x, y) for x in range(80, 800, 40) for y in range(180, 600, 40)
                if all(abs(d.pos[0] - x) > 90 or abs(d.pos[1] - y) > 90 for d in t.dice))
    hold(app, spot, *SHAKE)
    assert t.step == 3 and t.kept == 1 and t.game.turn_points == 100 and sum(bool(d.throw) for d in t.dice) == 5


def test_shaking_after_hot_dice(app):
    t = turn(app, [1, 2, 3, 4, 5, 6, 1, 1, 1, 2, 3, 4])
    t.pick_best()
    assert len(t.selected) == 6
    for d in t.dice:
        d.pos = 700, 560                # out of the way
    hold(app, *SHAKE)
    assert t.mode == "rolling" and t.kept == 0 and t.game.turn_points == 1500 and all(d.throw for d in t.dice)


def picture(size=64, high=None):
    """A PNG; for cards if it is higher than wide."""
    import io
    s = pygame.Surface((size, high or size), pygame.SRCALPHA)
    pygame.draw.circle(s, (0, 160, 90), (size // 2, size // 2), size // 2)
    out = io.BytesIO()
    pygame.image.save(s, out, "x.png")
    return out.getvalue()


def test_pictures_on_dice(app):
    from tenthousand.net import read_picture
    data, cfg = picture(), app.settings
    assert app.ui.skins.get("") is None and app.ui.skins.get("star") is None
    said = []

    class Line:
        skins, pictures, wearing = ({"star": ("Star", read_picture(data))}, ["star"], [], [], []), A.net.deque(), []
        holding, large, purse, looks, sets = [], {}, None, {}, None
        banners, prints, bone, tops, can = None, A.net.deque(), "", [], set()
        look = staticmethod(lambda *what: said.append(what))
        say = staticmethod(lambda **what: said.append(what))
    line = Line()
    for _ in range(3):
        app.ui.skins.keep_up(line)
    assert said == [(*cfg.me[2:], "star", "", "", ""), {"t": "skin", "id": "star"}] and cfg.skin == "star", "asked for once"
    line.pictures.append(("star", data[:-1], False))
    app.ui.skins.keep_up(line)
    assert app.ui.skins.get("star") is None, "not what was announced"
    line.pictures.append(("star", data, False))
    app.ui.skins.keep_up(line)
    assert app.ui.skins.get("star").get_size() == (64, 64)
    # Only on our own dice, also without a connection later on
    again = A.App((320, 200))
    assert again.settings.skin == "star" and again.ui.skins.get("star") and again.settings.wearing == ["star", ""]
    t = again.scene = A.Table(again)
    assert [p[2] for p in t.paints] == ["star", ""]
    step(again, 3, keys=[pygame.K_SPACE])
    assert A.FreeRoll(again).paints[0][2] == "star"
    again.go_setup()
    step(again)
    again.scene.edit(0)
    step(again)
    step(again, click=(444, 568))
    assert again.settings.skin == ""
    again.scene.edit(1)
    step(again)
    step(again, click=(444, 568))
    assert again.settings.skin == "", "the others have none to choose from"
    # Not allowed any more
    line.skins = {}, [], [], [], []
    app.ui.skins.keep_up(line)
    assert cfg.skin == "" and app.ui.skins.get("star") is None


def test_the_pips_stay_on_top():
    from tenthousand import dice3d
    pygame.display.set_mode((10, 10))
    skin = pygame.Surface((64, 64), pygame.SRCALPHA)
    skin.fill((0, 200, 0))
    for face in range(1, 7):
        plain, with_it = (dice3d.render(dice3d.FACE_UP[face], 120, skin=s) for s in (None, skin))
        dark = [(x, y) for x in range(0, plain.get_width(), 2) for y in range(0, plain.get_height(), 2)
                if plain.get_at((x, y))[3] == 255 and max(plain.get_at((x, y))[:3]) < 45]
        assert len(dark) > 40
        for spot in dark:
            assert max(with_it.get_at(spot)[:3]) < 60, "a pip is covered"
        assert any(with_it.get_at((x, y))[1] > 2 * with_it.get_at((x, y))[0] + 40 for x in range(0, 216, 4) for y in range(0, 216, 4))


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


def test_records_from_play(app):
    t = turn(app, [1, 1, 1, 5, 2, 3, 5, 2], house=False)
    step(app, keys=[pygame.K_a])
    step(app, keys=[pygame.K_SPACE])            # 1,050 from one throw, then two dice
    while t.mode != "choose":
        step(app)
    step(app, keys=[pygame.K_a])
    step(app, keys=[pygame.K_RETURN])
    best = A.Records(app.records.path).best     # as saved on disk
    assert (best["roll"]["value"], best["roll"]["detail"]) == (1050, "Three 1s + 5")
    assert (best["turn"]["value"], best["turn"]["detail"], best["turn"]["name"]) == (1100, "2 rolls", "A")
    assert t.toast is None and "bust" not in best


def test_records_for_wins_busts_and_beaten_ones(app):
    app.records.offer("roll", 50, "Old")
    t = turn(app, [1, 2, 3, 3, 4, 6, 2, 3, 4, 6, 6], house=False)
    step(app, keys=[pygame.K_a])
    step(app, keys=[pygame.K_SPACE])
    assert t.toast[0] == "New record!  Highest single roll: 100"
    while t.mode != "bust":
        step(app)
    assert app.records.value("bust") == 100
    a, b = t.game.players
    a.total, b.total, a.history = 10_400, 9_000, [None] * 12
    t.finish()
    assert [app.records.value(k) for k in ("win", "margin", "close", "quick")] == [10_400, 1_400, 1_400, 12]
    assert app.records.value("level") is None, "only people were playing"
    step(app)
    assert t.news == "6 new records this game"
    step(app, click=(330, 750))                 # Records button under the podium
    assert app.overlay == "records" and app.scene is t
    step(app, keys=[pygame.K_ESCAPE])
    assert app.overlay is None and app.scene is t


def test_computers_do_not_set_records(app):
    t = turn(app, [1, 1, 1, 5, 2, 3], house=False)
    t.game.players[0].cpu = True
    t.selected = {0, 1, 2}
    t.bank()
    assert app.records.best == {}


@pytest.mark.parametrize("level,value", [("easy", 1), ("medium", 2), ("hard", 3)])
def test_the_hardest_computer_beaten(app, level, value):
    app.settings.players = [A.seat("Ann"), A.seat("Computer", True)]
    app.settings.rules = Rules(level=level)

    def play(mine, theirs):
        t = app.scene = A.Table(app)
        me, cpu = t.game.players
        me.total, cpu.total = mine, theirs
        me.history = cpu.history = [None] * 9
        t.finish()
    play(9_000, 10_100)
    assert app.records.value("level") is None, "lost"
    play(10_200, 10_100)
    best = app.records.best["level"]
    assert (best["value"], best["name"]) == (value, "Ann") and A.shown("level", value) == level.title()
    app.settings.rules = Rules(level="easy")
    play(10_300, 10_100)
    assert app.records.value("level") == value, "an easier one changes nothing"


def test_clearing_records_takes_two_clicks(app):
    app.records.offer("win", 10_000, "A")
    app.records.offer("r_win", 500, "A")
    step(app, click=(660, 747))
    assert app.overlay == "records"
    step(app, click=(390, 680))
    assert app.records.best
    step(app, click=(390, 680))
    assert list(A.Records(app.records.path).best) == ["r_win"], "each game has its own"
    step(app, click=(722, 122))                 # the page of Rummy
    step(app, click=(390, 680))
    step(app, click=(390, 680))
    assert A.Records(app.records.path).best == {}


def test_record_book(tmp_path):
    book = A.Records(tmp_path / "records.json")
    assert book.offer("close", 200, "A") and not book.offer("close", 300, "B") and book.offer("close", 50, "C")
    assert book.offer("win", 10_000, "A") and not book.offer("win", 10_000, "B")
    book.path.write_text("{broken")
    assert A.Records(book.path).best == {}
    assert (tmp_path / "records.damaged.json").read_text() == "{broken"


def test_busts_on_the_pad(app):
    t = turn(app, [1, 2, 3, 3, 4, 6, 2, 3, 4, 6, 6], house=False)
    step(app, keys=[pygame.K_a])
    step(app, keys=[pygame.K_SPACE])            # keeps 100, then busts
    while t.seat == 0:
        step(app)
    a = t.game.players[0]
    a.history += [700, None]                    # and later a bust on the first throw
    a.lost[2] = 0
    assert t.pad_lines(a) == [("bust", "bust −100"), ("total", "700"), ("bust", "bust")]
    app.overlay = "menu"
    step(app, click=(640, 416))
    assert t.pad_lines(a) == [("bust", "bust"), ("total", "700"), ("bust", "bust")]
    step(app, click=(640, 416))
    assert t.pad_lines(a) == [("total", "700")]
    a.history.append(1500)                      # hidden busts do not break the sum
    assert t.pad_lines(a)[1:] == [("add", "+ 800"), ("total", "1,500")]
    assert A.Settings().busts == "hide"         # remembered
    step(app, click=(640, 416))
    assert app.settings.busts == "points"


def test_title_bar_shows_the_version(app):
    from tenthousand import VERSION
    assert pygame.display.get_caption()[0] == f"10,000  v{VERSION}"


def free_roll(app, rolls, until):
    """Start a free roll with the given dice coming up."""
    step(app, click=(497, 746))
    free, dice = app.scene, iter(rolls)
    assert isinstance(free, A.FreeRoll)
    free.game.rng = type("R", (), {"randint": lambda *_: next(dice)})()
    press(app, pygame.K_SPACE, until)
    return free


def press(app, key, until):
    step(app, keys=[key])
    for _ in range(400):
        if app.scene.mode == until:
            return
        step(app)
    raise AssertionError(app.scene.mode)


def test_free_roll_goes_on_until_a_bust(app):
    app.settings.set_rule(house=True)
    free = free_roll(app, [1, 1, 1, 2, 3, 3,  5, 5, 5,  1, 2, 2, 3, 4, 6,  2, 2, 3, 4, 6,
                           2, 2, 3, 3, 4, 6], "choose")
    step(app, keys=[pygame.K_a])
    press(app, pygame.K_SPACE, "choose")                # keeps 1,000
    step(app, keys=[pygame.K_a])
    press(app, pygame.K_RETURN, "choose")               # keeps 500: hot dice, so Enter rolls all six
    assert free.game.turn_points == 1500 and free.game.turn_hots == 1
    step(app, keys=[pygame.K_1])
    press(app, pygame.K_SPACE, "bust")                  # keeps 100, then busts
    assert free.top == [(1600, 4)] and "ever" in free.toast[0]
    assert free.banner[1] == "1,600 points in 4 rolls"
    while free.mode != "ready":
        step(app)
    press(app, pygame.K_SPACE, "bust")                  # nothing at all on the first throw
    assert free.top == [(1600, 4), (0, 1)] and free.runs == 2 and free.sum == 1600
    saved = A.Records(app.records.path).best
    assert list(saved) == ["free"], "practice must not touch the game's records"
    assert saved["free"]["value"] == 1600 and saved["free"]["detail"] == "4 rolls, 1 hot dice, house rules"


def test_free_roll_straight_and_leaving(app):
    app.settings.set_rule(house=True)
    free = free_roll(app, [1, 2, 3, 3, 4, 5, 6,  2, 2, 3, 3, 4, 6], "choose")
    press(app, pygame.K_s, "choose")
    assert len(free.selected) == 6
    press(app, pygame.K_SPACE, "bust")
    assert free.top == [(1500, 2)]
    step(app, keys=[pygame.K_ESCAPE])
    assert app.overlay == "menu"
    step(app, click=(640, 544))
    assert isinstance(app.scene, A.Setup) and app.overlay is None
