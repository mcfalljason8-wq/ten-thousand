"""The first screen: every game there is, and the way to the others online.

Another game needs a line in CHOICES, a picture assets/banner-<key>.jpg, 16 by 9, and an App.go_... for
its own setup screen. Without one it is still to come."""
from collections import namedtuple

import pygame

from . import VERSION
from .holdem_table import draw_chips
from .rummy_table import Art
from .ui import ASSETS, BRASS, CREAM, FADED, INK, SOFT, UI

Choice = namedtuple("Choice", "key name line go banner", defaults=(True,))
CHOICES = (Choice("dice", "10,000", "Six dice. Push your luck.", "go_setup"),
           Choice("rummy", "Rummy", "Lay down runs. Dig into the path.", "go_rummy"),
           Choice("holdem", "Texas Hold ’Em", "Two cards, five to share. All in?", "go_holdem", False),       # drawn, until it has a banner
           Choice("domino", "Dominoes", "Match the ends. Count the fives.", "go_domino"),
           Choice("spades", "Spades", "Coming soon", ""), Choice("war", "War", "Coming soon", ""))
SHAPE = 16 / 9


class Home:
    wire = focus = None

    def __init__(self, app):
        self.app, self.ui = app, app.ui
        self.pictures = {}
        self.art = Art(self.ui) if type(self.ui) is UI else None

    def update(self, dt):
        pass

    @property
    def choices(self):
        """The games there are, and those to come."""
        return list(CHOICES)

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

    def spread(self, across, left, top, width, height, gap):
        """(choice, where its tile is): rows of as many as across, as large as fits, in the middle of that area."""
        n = len(self.choices)
        rows = -(-n // across)
        h = min((width - gap * (across - 1)) / across / SHAPE, (height - gap * (rows - 1)) / rows)
        w = h * SHAPE
        top += (height - rows * h - (rows - 1) * gap) / 2
        for i, choice in enumerate(self.choices):
            row, k = divmod(i, across)
            here = min(across, n - row * across)        # the last row may be shorter
            x = left + (width - here * w - (here - 1) * gap) / 2 + k * (w + gap)
            yield choice, (x, top + row * (h + gap), w, h)

    def tiles(self):
        n = len(self.choices)
        return self.spread(n if n <= 3 else 2 if n == 4 else 3, 58, 142, 1164, 434, 18)

    def draw(self):
        ui, app, cfg = self.ui, self.app, self.app.settings
        ui.screen.blit(app.backdrop("home"), (0, 0))
        ui.text("Pick a game", 58, 84, "display", 64)
        for i, (choice, r) in enumerate(self.tiles()):
            x, y, w, h = r
            hot = bool(choice.go) and ui.over(r)
            if choice.banner:
                self.draw_banner(choice.key, r)
            else:
                getattr(self, "draw_" + choice.key)(x + w / 2, y + h * .355, h * .31)
                ui.text(choice.name, x + w / 2, y + h * .71, "display", h * .16, BRASS if hot else CREAM, "center")
                ui.text(choice.line, x + w / 2, y + h * .845, "ui", h * .09, SOFT, "center")
            if hot:
                ui.box(r, BRASS, 14, (255, 226, 160), 4, 46)
            if not choice.go:
                continue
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

    def draw_banner(self, key, r):
        ui, at = self.ui, self.ui.rect(r)
        kept = key, at.size
        if kept not in self.pictures:
            art = pygame.image.load(str(ASSETS / f"banner-{key}.jpg")).convert()
            img = pygame.transform.smoothscale(art, at.size).convert_alpha()
            shape = pygame.Surface(at.size, pygame.SRCALPHA)
            pygame.draw.rect(shape, (255, 255, 255), shape.get_rect(), border_radius=ui.px(14))
            img.blit(shape, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            self.pictures[kept] = img
        ui.screen.blit(self.pictures[kept], at)

    # -- the picture of a game without a banner: in the middle of x, y and about so high --
    def draw_card(self, card, x, y, w, turn):
        ui, key = self.ui, (card, self.ui.px(w), turn)
        if key not in self.pictures:
            self.pictures[key] = pygame.transform.rotozoom(self.art.get(card, key[1]), turn, 1)
        ui.screen.blit(self.pictures[key], self.pictures[key].get_rect(center=tuple(map(round, ui.pt(x, y)))))

    def draw_holdem(self, x, y, size):
        self.draw_card(0, x - size * .36, y - size * .04, size * .8, 9)
        self.draw_card(13, x + size * .14, y, size * .8, -8)
        draw_chips(self.ui, x + size * .92, y + size * .5, 4490, size * .36, 2)
