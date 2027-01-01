"""Choosing colors: for dice, and for dominoes."""
import colorsys

import pygame

from . import dice3d
from .ui import CREAM, INK, PAPER, RED

SWATCHES = (dice3d.IVORY, (255, 255, 255), (32, 30, 36), (178, 32, 38), (226, 118, 34),
            (226, 180, 62), (32, 122, 68), (36, 80, 176), (106, 54, 154), (228, 122, 164))


def contrast(a, b):
    """1 (identical) to 21 (black on white)."""
    def light(color):
        parts = [(v / 255 / 12.92 if v <= 10 else ((v / 255 + .055) / 1.055) ** 2.4) for v in color]
        return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2] + .05
    x, y = light(a), light(b)
    return max(x, y) / min(x, y)


class Picker:
    """The sheet on which something is colored, for a screen with app, ui, hsv, drag and turn."""
    PAINT = (2, "Dice"), (3, "Pips")        # (place in painted, name)
    CLASSIC = dice3d.IVORY, dice3d.PIP
    part = 2
    drag, turn = None, 0.0

    @property
    def painted(self):
        """The list with the colors, from place 2 on."""
        raise NotImplementedError

    painting = ""                           # the title

    def show_painted(self, player):
        """What is being colored, in the middle of 444, 366."""

    def more_paint(self, player):
        """More buttons."""

    def show_part(self, part):
        self.part = part
        color = self.painted[part]
        self.hsv = list(colorsys.rgb_to_hsv(*(v / 255 for v in color)))

    def set_color(self, color):
        player = self.painted
        player[self.part] = tuple(color)
        if self.part == 2 and contrast(player[2], player[3]) < 2.5:     # keep the pips readable
            player[3] = max((dice3d.PIP, dice3d.IVORY), key=lambda c: contrast(c, player[2]))

    def draw_picker(self, dt):
        ui, player = self.ui, self.painted
        ui.box((290, 120, 700, 560), PAPER, 10)
        ui.text(self.painting, 322, 164, "handb", 28, INK)
        ui.box((322, 206, 244, 330), (24, 84, 80), 14, (46, 27, 19), 4)
        self.turn += dt
        self.show_painted(player)
        wide = (368 - 10 * len(self.PAINT)) / len(self.PAINT)
        for k, (part, label) in enumerate(self.PAINT):
            on = self.part == part
            if ui.button((600 + (wide + 10) * k, 206, wide, 44), label, primary=on, ink=not on, size=18):
                self.show_part(part)
        for i, color in enumerate(SWATCHES):
            r = (600 + 74 * (i % 5), 270 + 54 * (i // 5), 62, 42)
            chosen = player[self.part] == color
            ui.box(r, color, 8, INK if chosen else (170, 160, 140), 4 if chosen else 2)
            if ui.clicked(r):
                self.app.sounds.play("tap")
                self.set_color(color)
                self.show_part(self.part)

        x, w = 706, 252
        if not ui.held:
            self.drag = None
        for k, label in enumerate(("Hue", "Strength", "Brightness")):
            y = 404 + 46 * k
            ui.text(label, 600, y, "ui", 17, INK)
            for step in range(28):
                shade = list(self.hsv)
                shade[k] = step / 27
                if k == 0:
                    shade[1:] = 1, .9       # show the hues even while the color is gray
                fill = [int(255 * v) for v in colorsys.hsv_to_rgb(*shade)]
                pygame.draw.rect(ui.screen, fill, ui.rect((x + step * w / 28, y - 9, w / 28 + 1, 18)))
            grab = (x - 12, y - 18, w + 24, 36)
            pressed = ui.clicked(grab)
            if pressed:
                self.drag = k
            if pressed or self.drag == k:
                self.hsv[k] = max(0.0, min(1.0, (ui.mouse[0] - x) / w))
                self.set_color(round(255 * v) for v in colorsys.hsv_to_rgb(*self.hsv))
            cx = x + w * self.hsv[k]
            ui.box((cx - 7, y - 15, 14, 30), CREAM, 6, INK, 2)
        if contrast(player[2], player[3]) < 1.8:
            ui.text("These pips will be hard to see.", 600, 546, "ui", 17, RED)

        self.more_paint(player)
        if ui.button((514, 602, 180, 50), "Classic ivory", ink=True, size=18):
            player[2:] = self.CLASSIC
            self.show_part(self.part)
        if ui.button((778, 602, 180, 50), "Done", primary=True, key=(pygame.K_ESCAPE,) + (pygame.K_RETURN, pygame.K_KP_ENTER)):
            self.app.overlay = None
            self.app.settings.save()
