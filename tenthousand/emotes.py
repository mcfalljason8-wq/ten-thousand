"""Emojis on the PC: playing them, in the chat and over the table, and choosing one."""
import io
import time

import pygame

from .emojis import code
from .lobby import Lobby
from .ui import BRASS, CREAM, DARK, FADED, FELT_DARK, INK, PAPER, W, H, Playing

BIG = 210                                   # over the table
ACROSS, ROWS = 3, 4                         # in the picker


class Emotes:
    BIG, TAG, MIDDLE = BIG, 17, (492, 300)  # over the table: its size, that of the name below it, and where those go who have no seat

    def __init__(self, app, emojis):
        self.app, self.ui, self.emojis = app, app.ui, emojis
        self.frames, self.sizes = {}, {}    # digest -> its pictures; (digest, number, width) -> one of them
        self.now = {}                       # who -> [key, seconds, whether it is over the table, when it began]
        self.page, self.to = 0, "table"     # of the picker; and where what is chosen goes: "table", "room" or "hall"

    def __bool__(self):
        return bool(self.emojis.all)

    # -- pictures and sounds --
    def load(self, key):
        about = self.emojis.all[key]
        if about.digest not in self.frames:
            self.frames[about.digest] = []
            try:
                sheet, sound = self.emojis.read(key)
                art, n = pygame.image.load(io.BytesIO(sheet)).convert_alpha(), about.size
                across = art.get_width() // n
                self.frames[about.digest] = [art.subsurface((i % across * n, i // across * n, n, n)).copy() for i in range(about.frames)]
                if sound and pygame.mixer.get_init():
                    self.app.sounds.bank["emoji " + about.digest] = pygame.mixer.Sound(io.BytesIO(sound))
            except (OSError, ValueError, KeyError, ZeroDivisionError, pygame.error):
                pass                        # damaged: it is left out
        return self.frames[about.digest]

    def draw(self, key, x, y, width, seconds=None):
        """With its middle at x, y. seconds: how long it has been playing; without, a picture that says what it is."""
        frames, about, px = self.load(key), self.emojis.all[key], self.ui.px(width)
        if not frames:
            return
        i = self.at(about, seconds)
        kept = about.digest, i, px
        if kept not in self.sizes:
            if len(self.sizes) > 400:
                self.sizes.clear()
            self.sizes[kept] = pygame.transform.smoothscale(frames[i], (px, px))
        left, top = self.ui.pt(x, y)
        self.ui.screen.blit(self.sizes[kept], (round(left - px / 2), round(top - px / 2)))

    @staticmethod
    def at(about, seconds):
        """Which of its pictures is seen."""
        return about.frames // 2 if seconds is None else min(about.frames - 1, int(seconds * 1000 / about.ms))

    def line(self, name, text, x, y, size):
        """A line of the chat that is an emoji, if it is one. y: its bottom. Returns how high it is, or 0."""
        key = self.emojis.find(text)
        if not key or not self.load(key):
            return 0
        now = self.now.get(name)
        playing = now and now[0] == key and name not in self.seen
        self.seen.add(name)                 # only the newest of theirs moves
        self.draw(key, x + size / 2, y - size / 2, size, now[1] if playing else None)
        if self.ui.clicked((x, y - size, size, size)) and name not in self.now:
            self.play(name, key, False)     # once more, just for me
        return size

    seen = frozenset()

    # -- playing --
    def length(self, key):
        return self.emojis.all[key].frames * self.emojis.all[key].ms / 1000

    def play(self, name, key, large):
        if name in self.now or not self.load(key):     # one at a time from everyone
            return
        self.ring(key)
        self.now[name] = [key, 0.0, large, time.monotonic()]

    def ring(self, key):
        self.app.sounds.play("emoji " + self.emojis.all[key].digest, .9)

    def heard(self, name, text, hall):
        """Someone said this just now."""
        app, key = self.app, self.emojis.find(text)
        if not key:
            return
        playing = isinstance(app.scene, Playing)
        if not playing:
            if isinstance(app.scene, Lobby) or app.overlay == "chat":
                self.play(name, key, False)
        elif not hall:
            self.play(name, key, True)
        elif app.overlay == "chat" and app.in_hall:
            self.play(name, key, False)

    def update(self, dt):
        line = self.app.scene.wire or self.app.line
        self.seen = set()
        for now in self.now.values():
            now[1] = time.monotonic() - now[3]      # like its sound, which does not wait when a frame takes long
        self.now = {name: now for name, now in self.now.items() if now[0] in self.emojis.all and now[1] < self.length(now[0])}
        if line:
            self.emojis.keep_up(line)
            while line.emotes:
                self.heard(*line.emotes.popleft())
        # get them ready one at a time, before anybody uses one
        new = next((key for key, about in self.emojis.all.items() if about.digest not in self.frames), None)
        if new:
            self.load(new)

    @property
    def me(self):
        scene = self.app.scene
        line = scene.wire or self.app.line
        if isinstance(scene, Playing) and not scene.wire:
            return scene.game.names[0] if hasattr(scene.game, "names") else self.app.settings.me[0]
        return line.name if line else self.app.settings.me[0]

    def send(self, key):
        """The one that was chosen."""
        app, scene = self.app, self.app.scene
        line = scene.wire or app.line
        if self.me in self.now:
            return
        if self.to == "table" and not scene.wire:       # alone: nobody else has to hear it
            self.play(self.me, key, True)
        elif line and line.on:
            line.talk(code(self.emojis.all[key].name), self.to == "hall")

    # -- over the table --
    @property
    def page_size(self):
        return W, H

    def draw_large(self):
        scene, ui, big, (wide_page, high_page) = self.app.scene, self.ui, self.BIG, self.page_size
        if not isinstance(scene, Playing):
            return
        names = list(getattr(scene.game, "names", ()))
        for name, (key, t, large, _) in self.now.items():
            if not large:
                continue
            x, y = scene.emote_at(names.index(name)) if name in names else self.MIDDLE
            grown = min(1, t / .16) * (1 + .12 * max(0, 1 - abs(t - .2) / .12))
            size = big * max(.1, grown)
            x, y = max(big / 2 + 8, min(wide_page - big / 2 - 8, x)), max(big / 2 + 8, min(high_page - big / 2 - 2 * self.TAG, y))
            self.draw(key, x, y, size, t)
            wide, high = ui.width(name, "bold", self.TAG) + 28, 1.76 * self.TAG
            ui.box((x - wide / 2, y + big / 2 - 6, wide, high), FELT_DARK, high / 2, BRASS, 2)
            ui.text(name, x, y + big / 2 - 7 + high / 2, "bold", self.TAG, CREAM, "center")

    # -- choosing one --
    def button(self, r, to):
        """Opens the picker."""
        keys = [key for key in self.emojis.mine if self.load(key)]
        if not keys:
            return False
        if self.ui.button(r, "", size=16):
            self.to, self.page, self.app.overlay = to, 0, "emojis"
            return True
        self.draw(keys[0], r[0] + r[2] / 2, r[1] + r[3] / 2, min(r[2], r[3]) * .86)
        return False

    def close(self):
        self.app.overlay = "chat" if self.to != "table" and isinstance(self.app.scene, Playing) else None

    def draw_picker(self):
        ui, all_ = self.ui, self.emojis.all
        keys = [key for key in self.emojis.mine if self.load(key)]
        x, y, w, h = 950, 250, 312, 484
        ui.box((x, y, w, h), PAPER, 12)
        ui.text("Emojis", x + 22, y + 34, "handb", 25, INK)
        pages = max(1, -(-len(keys) // (ACROSS * ROWS)))
        self.page %= pages
        over = None
        for k, key in enumerate(keys[self.page * ACROSS * ROWS:][:ACROSS * ROWS]):
            r = (x + 15 + 95 * (k % ACROSS), y + 62 + 88 * (k // ACROSS), 92, 85)
            if ui.over(r):
                over = key
                ui.box(r, (250, 218, 140), 10)
            self.draw(key, r[0] + 46, r[1] + 42, 78)
            if ui.clicked(r):
                self.close()
                self.send(key)
                return
        ui.text(ui.fit(all_[over].name, "ui", 15, w - 30) if over else "", x + w / 2, y + h - 64, "ui", 15, FADED, "center")
        if pages > 1 and ui.button((x + w - 100, y + 14, 82, 38), "More", size=16, ink=True):
            self.page += 1
        if (ui.button((x + 15, y + h - 50, w - 30, 40), "Close", size=16, ink=True, key=(pygame.K_ESCAPE,))
                or ui.click and not ui.over((x, y, w, h))):
            ui.click = None
            self.close()
