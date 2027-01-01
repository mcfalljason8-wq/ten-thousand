"""The first screen: every game there is, and the way to the others online.

Another game needs a line in CHOICES, a picture in both Homes (here and in mobile.py), and an
App.go_... for its own setup screen."""
from collections import namedtuple

import pygame

from . import VERSION, dice3d
from .domino_table import Bones
from .holdem_table import draw_chips
from .rummy_table import Art
from .ui import BRASS, CREAM, FADED, INK, SOFT, UI

Choice = namedtuple("Choice", "key name line go")
CHOICES = (Choice("dice", "10,000", "Six dice. Push your luck.", "go_setup"),
           Choice("rummy", "Rummy", "Lay down runs. Dig into the path.", "go_rummy"),
           Choice("holdem", "Texas Hold ’Em", "Two cards, five to share. All in?", "go_holdem"),
           Choice("domino", "Dominoes", "Match the ends. Count the fives.", "go_domino"))
FAN = (9, 10, 11, 12, 0)                # 10 J Q K A of spades; hearts are 13 further on
DICE = ((5, -.22, -1), (1, .12, 0), (6, .35, 1))       # face, turned by, place


def die_faces():
    """(orientation, place) of the dice on the picture of 10,000."""
    return [(dice3d.mul(dice3d.rot((0, 0, 1), turn), dice3d.FACE_UP[face]), at) for face, turn, at in DICE]


class Home:
    wire = focus = None

    def __init__(self, app):
        self.app, self.ui = app, app.ui
        self.pictures = {}
        self.art = Art(self.ui) if type(self.ui) is UI else None
        self.bones = Bones(self.ui) if self.art else None

    def update(self, dt):
        pass

    @property
    def choices(self):
        """The games this device can play."""
        return [c for c in CHOICES if getattr(self.app, c.go, None)]

    @property
    def status(self):
        """What to say about being online."""
        line = self.app.line
        if not line:
            return "Play with others, on PCs and phones."
        if not line.on:
            return "No connection right now. Still trying…" if line.trouble or line.been_on else "Connecting…"
        if line.hall_unread:
            name, text = line.hall_chat[-1]
            return f"{line.hall_unread} new in the lobby. {name}: {text}"
        names = [p["name"] for p in line.people]
        return "Online now: " + ", ".join(names) if names else "Nobody else is online right now."

    def open(self, choice):
        self.app.settings.save()
        getattr(self.app, choice.go)()

    def tiles(self):
        """(choice, where its tile is): one row for up to three games, then two or more."""
        n = len(self.choices)
        across = n if n <= 3 else 2 if n == 4 else 3
        rows = -(-n // across)
        gap, left, top, width, height = 26, 58, 168, 1164, 408
        w, h = (width - gap * (across - 1)) / across, (height - gap * (rows - 1)) / rows
        for i, choice in enumerate(self.choices):
            row, k = divmod(i, across)
            here = min(across, n - row * across)        # the last row may be shorter: in the middle
            x = left + (width - here * w - (here - 1) * gap) / 2 + k * (w + gap)
            yield choice, (x, top + row * (h + gap), w, h)

    def draw(self):
        ui, app, cfg = self.ui, self.app, self.app.settings
        ui.screen.blit(app.backdrop("home"), (0, 0))
        ui.text("Pick a game", 58, 84, "display", 64)
        for i, (choice, r) in enumerate(self.tiles()):
            x, y, w, h = r
            hot = ui.over(r)
            if hot:
                ui.box((x + 5, y + 5, w - 10, h - 10), BRASS, 18, BRASS, 3, 36)
            getattr(self, "draw_" + choice.key)(x + w / 2, y + h * (.38 if h > 300 else .355) - (3 if hot else 0), h * (.34 if h > 300 else .31))
            ui.text(choice.name, x + w / 2, y + h * .71, "display", min(44, h * .16), BRASS if hot else CREAM, "center")
            ui.text(choice.line, x + w / 2, y + h * .845, "ui", min(19, h * .09), SOFT, "center")
            if ui.clicked(r) or ui.take((pygame.K_1 + i, pygame.K_KP1 + i)):
                ui.on_tap()
                self.open(choice)
                return
        ui.text("Play online", 92, 636, "handb", 26, INK)
        ui.text(ui.fit(self.status, "ui", 18, 780), 92, 670, "ui", 18, FADED)
        if ui.button((962, 624, 226, 56), f"Play online ({app.line.hall_unread})" if app.line and app.line.hall_unread else "Play online", True, True, 21, (pygame.K_o,)):
            cfg.save()
            app.go_lobby()
            return
        if ui.button((58, 726, 160, 48), f"Sound: {'on' if cfg.sound else 'off'}", size=18):
            cfg.sound = not cfg.sound
            cfg.save()
        if ui.button((230, 726, 160, 48), "Window" if app.full else "Full screen", size=18):
            app.toggle_full()
            return
        release = app.updater.release
        if ui.button((402, 726, 160, 48), "Rewards", size=18):
            app.go_rewards()
            return
        if release and ui.button((574, 726, 210, 48), f"Update to {release[0]}", size=18):
            app.overlay = "update"
        ui.text(f"v{VERSION}", 1080, 750, "ui", 16, SOFT, "midright")
        if ui.button((1102, 726, 120, 48), "Quit", size=18):
            app.running = False

    # -- the pictures: in the middle of x, y and about so high --
    def draw_dice(self, x, y, size):
        ui, (_, _, body, pips) = self.ui, self.app.settings.me
        side = ui.px(size * .62)
        shade = self.pictures.get(side)
        if shade is None:
            shade = self.pictures[side] = dice3d.shadow(side, 1)
        for r, at in die_faces():
            cx, cy = ui.pt(x + at * size * .92, y + abs(at) * size * .08)
            ui.screen.blit(shade, shade.get_rect(center=(round(cx + side * .06), round(cy + side * .12))))
            img = dice3d.still(r, side, body=body, pips=pips)
            ui.screen.blit(img, img.get_rect(center=(round(cx), round(cy))))

    def draw_card(self, card, x, y, w, turn):
        ui, key = self.ui, (card, self.ui.px(w), turn)
        if key not in self.pictures:
            self.pictures[key] = pygame.transform.rotozoom(self.art.get(card, key[1]), turn, 1)
        ui.screen.blit(self.pictures[key], self.pictures[key].get_rect(center=tuple(map(round, ui.pt(x, y)))))

    def draw_rummy(self, x, y, size):
        for k, card in enumerate(FAN):
            self.draw_card(card + 13, x + (k - 2) * size * .36, y + (k - 2) ** 2 * size * .035, size * .72, -11 * (k - 2))

    def draw_holdem(self, x, y, size):
        self.draw_card(0, x - size * .36, y - size * .04, size * .8, 9)
        self.draw_card(13, x + size * .14, y, size * .8, -8)
        draw_chips(self.ui, x + size * .92, y + size * .5, 4490, size * .36, 2)

    def draw_domino(self, x, y, size):
        self.bones.paint = self.app.settings.tiles[2:]
        for tile, at, down, turn in ((27, -.62, .05, 14), (23, .02, -.04, -4), (12, .66, .06, -20)):
            self.bones.draw(tile, x + at * size, y + down * size, size * .5, turn)
