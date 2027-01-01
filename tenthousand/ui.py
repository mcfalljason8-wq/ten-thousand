"""Drawing helpers. Everything is laid out on a 1280 x 800 page and scaled to
the window, so text and shapes stay sharp at any size."""
import math
import sys
from pathlib import Path

import pygame

from . import dice3d

W, H = 1280, 800
ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent)) / "tenthousand" / "assets"

PAPER = (240, 230, 205)
PAPER_LINE = (196, 200, 196)
INK = (42, 48, 82)
FADED = (134, 134, 148)
RED = (178, 52, 44)
CREAM = (245, 236, 216)
SOFT = (196, 178, 154)
BRASS = (222, 174, 88)
BRASS_HOT = (240, 197, 116)
DARK = (34, 21, 16)
FELT_DARK = (15, 56, 54)

FONTS = {"display": ("palab.ttf", "palatinolinotype"), "ui": ("segoeui.ttf", "segoeui"),
         "bold": ("seguisb.ttf", "segoeui"), "hand": ("segoepr.ttf", "segoeprint"),
         "handb": ("segoeprb.ttf", "segoeprint")}


class Playing:
    """A screen with a game under way. wire is the line to the server when it is played online."""
    kick = None                         # player the room's owner is about to remove
    podium = None                       # the show at the end of the game

    EMOJI = (1220, 742, 42, 42)         # where its button is

    def emote_at(self, p):
        """The place of a player, where their emojis are shown."""
        return 492, 300

    def notify(self, text, brief=False):
        """Show a line over the table."""
        raise NotImplementedError

    @property
    def decides(self):
        """Whether a person here decides what happens after the game."""
        return not self.wire or self.wire.runs

    def hear_room(self):
        """What people say, and whether we are still in the room."""
        wire = self.wire
        while wire.heard:
            name, text = wire.heard.popleft()
            if self.app.overlay != "chat" or self.app.in_hall:
                self.sounds.play("pick")
                self.notify(f"{name}: {text}")
        if wire.ended:
            self.app.leave_network(wire.ended)
        elif wire.room is None:                 # removed from it, or it closed
            self.app.go_lobby()
        elif not wire.on:
            self.notify("Connection lost. Trying again…", True)

    def someone_moved(self, kind, msg):
        """Someone left, came back, or a computer plays on for them."""
        name = self.wire.players[msg["seat"]][0]
        if kind != "away":
            self.notify(f"The computer plays on for {name}." if kind == "cpu" else f"{name} is back.")
        elif msg["away"]:
            self.notify(f"{name} is away.")

    def end_for_all(self):
        self.wire.say(t="stop")                 # the answer brings everyone back to the room
        self.app.overlay = None


class UI:
    def __init__(self):
        self.mouse = (-1, -1)
        self.click = None
        self.held = False
        self.keys = []
        self.typed = ""
        self.hot = False
        self.on_tap = lambda: None
        self.resize(pygame.display.get_surface())

    def resize(self, screen):
        self.screen = screen
        w, h = screen.get_size()
        self.s = max(.3, min(w / W, h / H))
        self.ox, self.oy = (w - W * self.s) / 2, (h - H * self.s) / 2
        self._fonts, self._texts, self._boxes, self._pictures = {}, {}, {}, {}

    # -- coordinates ---------------------------------------------------------
    def px(self, v):
        return max(1, round(v * self.s))

    def pt(self, x, y):
        return self.ox + x * self.s, self.oy + y * self.s

    def rect(self, r):
        x, y = self.pt(r[0], r[1])
        return pygame.Rect(round(x), round(y), self.px(r[2]), self.px(r[3]))

    def page(self, pos):
        return (pos[0] - self.ox) / self.s, (pos[1] - self.oy) / self.s

    # -- text ------------------------------------------------------------------
    def font(self, name, size):
        key = name, self.px(size)
        if key not in self._fonts:
            file, family = FONTS[name]
            path = Path("C:/Windows/Fonts") / file
            self._fonts[key] = (pygame.font.Font(str(path), key[1]) if path.exists()
                                else pygame.font.SysFont(family, key[1]))
        return self._fonts[key]

    def width(self, text, font, size):
        return self.font(font, size).size(text)[0] / self.s

    def fit(self, text, font, size, width):
        if self.width(text, font, size) <= width:
            return text
        while text and self.width(text + "…", font, size) > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def wrap(self, text, font, size, width, first=None):
        """The text in lines no wider than width; the first may have another width."""
        lines, room = [""], width if first is None else first
        for word in text.split():
            if lines[-1] and self.width(f"{lines[-1]} {word}", font, size) > room:
                lines.append("")
                room = width
            while self.width(word, font, size) > room:      # one endless word
                n = next((n for n in range(len(word), 1, -1) if self.width(word[:n], font, size) <= room), 1)
                lines[-1], word = word[:n], word[n:]
                lines.append("")
                room = width
            lines[-1] = f"{lines[-1]} {word}".strip()
        return lines

    def face(self, x, y, size, look):
        """What stands next to someone's name, with its middle at x, y: their avatar, or else a die in their colors.
        look: (body, pips, avatar)"""
        body, pips, skin = look
        art, side = self.skins.get(skin), self.px(size * 1.15)
        if not art:
            img = dice3d.still(dice3d.FACE_UP[5], self.px(size * .8), body=body, pips=pips)
        else:
            key = "face", art, side
            img = self._boxes.get(key)
            if img is None:
                img = self._boxes[key] = pygame.transform.smoothscale(art.convert_alpha(), (side, side))
        self.screen.blit(img, img.get_rect(center=self.pt(x, y)))

    emotes = None                       # emotes.py

    def chat(self, lines, x, bottom, width, height, size, color, faded, looks=None):
        """The newest lines of a chat, as many as fit, ending at bottom. looks: name -> look, for face()."""
        pitch, y, x0 = size * (1.35 if looks is None else 1.45), bottom - size * .7, x
        for name, text in reversed(lines):
            look = looks and looks.get(name)
            room = size * 2.3 if looks is not None else 0
            x = x0 + room
            lead = self.width(f"{name}:  ", "bold", size)
            tall = 0
            if self.emotes and y - size * 2.9 >= bottom - height:           # an emoji instead of words
                tall = self.emotes.line(name, text, x + lead, y + size * .7, size * 3.6)
            if tall:
                if look:
                    self.face(x0 + size, y, size * 1.7, look)
                self.text(f"{name}:", x, y, "bold", size, faded)
                y -= tall + size * .5
                continue
            rows = self.wrap(text, "ui", size, width - room, width - room - lead)
            y -= pitch * (len(rows) - 1)
            if y < bottom - height + size * .7:
                return
            if look:
                self.face(x0 + size, y, size * 1.7, look)
            self.text(f"{name}:", x, y, "bold", size, faded)
            for k, row in enumerate(rows):
                self.text(row, x + (0 if k else lead), y + pitch * k, "ui", size, color)
            y -= pitch * 1.15 if looks is None else size * 2.05

    def text(self, text, x, y, font="ui", size=18, color=CREAM, anchor="midleft", alpha=255):
        key = text, font, self.px(size), tuple(color)
        img = self._texts.get(key)
        if img is None:
            if len(self._texts) > 600:
                self._texts.clear()
            img = self._texts[key] = self.font(font, size).render(text, True, color)
        if font == "display":
            y += size * .22             # Palatino sits high in its line box
        img.set_alpha(alpha)
        r = img.get_rect(**{anchor: tuple(round(v) for v in self.pt(x, y))})
        self.screen.blit(img, r)
        return r

    # -- shapes ----------------------------------------------------------------
    def box(self, r, color, radius=10, border=None, line=2, alpha=255):
        r = self.rect(r)
        key = r.size, tuple(color), radius, border, line
        img = self._boxes.get(key)
        if img is None:
            if len(self._boxes) > 300:
                self._boxes.clear()
            k = 3
            big = pygame.Surface((r.w * k, r.h * k), pygame.SRCALPHA)
            big.fill((*(border or color)[:3], 0))
            rad = self.px(radius) * k
            pygame.draw.rect(big, border or color, big.get_rect(), border_radius=rad)
            if border:
                b = self.px(line) * k
                inner = big.get_rect().inflate(-2 * b, -2 * b)
                pygame.draw.rect(big, color, inner, border_radius=max(0, rad - b))
            img = self._boxes[key] = pygame.transform.smoothscale(big, r.size)
        img.set_alpha(alpha)
        self.screen.blit(img, r)

    def line(self, x1, y1, x2, y2, color, width=1):
        pygame.draw.line(self.screen, color, self.pt(x1, y1), self.pt(x2, y2), self.px(width))

    def shade(self, alpha):
        self.veil((14, 8, 6), alpha)

    def veil(self, color, alpha):
        """The whole window in a color."""
        if alpha >= 255:
            self.screen.fill(color)
            return
        veil = pygame.Surface(self.screen.get_size())
        veil.fill(color)
        veil.set_alpha(alpha)
        self.screen.blit(veil, (0, 0))

    # -- the large things of the show around a game (show.py) --
    def shape(self, points, color):
        pygame.draw.polygon(self.screen, color, [self.pt(x, y) for x, y in points])

    def glow(self, x, y, radius, color, strength):
        """Light around x, y; strength 0 to 1."""
        strength = round(strength * 10) / 10
        key = "glow", self.px(radius) // 8 * 8, tuple(color), strength
        if not strength or not key[1]:
            return
        img = self._boxes.get(key)
        if img is None:
            small = pygame.Surface((64, 64))
            for i in range(64):
                for k in range(64):
                    far = max(0.0, 1 - math.hypot(i - 31.5, k - 31.5) / 31.5)
                    small.set_at((i, k), [int(c * strength * far * far) for c in color])
            img = self._boxes[key] = pygame.transform.smoothscale(small, (2 * key[1], 2 * key[1])).convert()
        self.screen.blit(img, img.get_rect(center=self.pt(x, y)), special_flags=pygame.BLEND_RGB_ADD)

    def picture(self, kind, skin, x, y, w, scale=1.0, turn=0.0, alpha=255):
        """The large picture skin with its middle at x, y: on its own, or as the back of a card or a domino. A picture
        that is not square takes as much room as one that is w wide and high."""
        art = self.skins.big(skin)
        key = kind, art, self.px(w)
        img = self._pictures.get(key)
        if img is None:
            if len(self._pictures) > 40:
                self._pictures.clear()
            if kind == "cards":
                from .rummy_table import Art
                img = Art(self).make(None, key[2], art)
            elif kind == "bone":
                from .domino_table import CLASSIC, Bones
                img = Bones.make(None, key[2], *CLASSIC, art)
            else:
                shape = art.get_width() / art.get_height()
                wide = key[2] * min(1.12, max(.8, math.sqrt(shape)))
                img = pygame.transform.smoothscale(art, (round(wide), round(wide / shape)))
            self._pictures[key] = img
        if scale != 1 or turn:
            img = pygame.transform.rotozoom(img, turn, scale)
        img.set_alpha(alpha)
        self.screen.blit(img, img.get_rect(center=self.pt(x, y)))

    bones = None

    def bone(self, tile, paint, x, y, w, turn, alpha=255, shadow=False, back=""):
        """A domino, w wide, with its middle at x, y. back: the picture on its back, if it is that we see."""
        from .domino_table import Bones
        self.bones = self.bones or Bones(self)
        self.bones.paint, self.bones.back = paint, back
        self.bones.draw(tile, x, y, w, turn, 0 if tile is None else 1, alpha, shadow)

    def big_die(self, x, y, side, r, body, pips):
        img = dice3d.render(r, self.px(side), body=body, pips=pips)
        self.screen.blit(img, img.get_rect(center=self.pt(x, y)))

    # -- controls ----------------------------------------------------------------
    def over(self, r):
        x, y = self.mouse
        return r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]

    def clicked(self, r):
        """True when r was clicked this frame. Also shows the hand cursor."""
        if self.over(r):
            self.hot = True
            if self.click:
                self.click = None
                return True
        return False

    def button(self, r, label, enabled=True, primary=False, size=19, key=None, ink=False):
        x, y, w, h = r
        hover = enabled and self.over(r)
        if hover and self.held:
            y += 2
        if primary:
            fill, edge, text = (BRASS_HOT if hover else BRASS), (122, 84, 34), DARK
        elif ink:
            fill, edge, text = ((250, 243, 224) if hover else PAPER), FADED, INK
        else:
            fill, edge, text = ((92, 60, 44) if hover else (62, 39, 29)), (138, 100, 72), CREAM
        alpha = 255 if enabled else 95
        self.box((x, y, w, h), fill, 10, edge, 2, alpha)
        self.text(label, x + w / 2, y + h / 2 - 1, "bold", size, text, "center", alpha)
        pressed = enabled and (self.clicked(r) or (key and self.take(key)))
        if pressed:
            self.on_tap()
        return bool(pressed)

    def take(self, wanted):
        """Use up a key press if one of the wanted keys was hit."""
        for k in wanted:
            if k in self.keys:
                self.keys.remove(k)
                return True
        return False

    def typing(self, text, limit):
        """The text after this frame's typing."""
        for ch in self.typed:
            if ch.isprintable() and len(text) < limit:
                text += ch
        return text[:-1] if self.take((pygame.K_BACKSPACE,)) else text

    def field(self, r, text, focused, hint=""):
        """Text box; returns True when clicked."""
        x, y, w, h = r
        self.box(r, (250, 243, 224), 6, BRASS if focused else PAPER_LINE, 2)
        shown = text
        while self.width(shown, "bold", 19) > w - 28:
            shown = shown[1:]
        self.text(shown or hint, x + 12, y + h / 2 - 1, "bold" if shown else "ui", 19,
                  INK if shown else FADED)
        if focused and pygame.time.get_ticks() % 1000 < 550:
            cx = x + 13 + self.width(shown, "bold", 19)
            self.line(cx, y + 11, cx, y + h - 11, INK, 2)
        return self.clicked(r)

    def toggle(self, x, y, on, enabled=True):
        """Switch centred on y; returns the new value."""
        r = (x, y - 14, 52, 28)
        alpha = 255 if enabled else 90
        self.box(r, BRASS if on else (30, 72, 70), 14, (12, 40, 40), 2, alpha)
        self.box((x + (27 if on else 4), y - 10, 21, 20), CREAM if on else SOFT, 10, alpha=alpha)
        if enabled and self.clicked(r):
            self.on_tap()
            return not on
        return on
