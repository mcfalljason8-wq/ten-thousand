"""Screens for playing online: reaching the server, choosing a room, waiting in it."""
import pygame

from . import dice3d, net
from .ui import BRASS, CREAM, FADED, INK, PAPER_LINE, SOFT

PALE = (158, 196, 188)
RULE = (44, 112, 106)
ENTER = (pygame.K_RETURN, pygame.K_KP_ENTER)
IVORY = net.IVORY, net.PIP


class Lobby:
    def __init__(self, app, wire=None, note=""):
        self.app, self.ui = app, app.ui
        self.wire = wire                # the line to the server, once there is one
        self.note = note
        self.focus = None
        self.draft = ""                 # what is being typed into the chat
        pygame.key.set_repeat(400, 40)
        cfg = app.settings
        if not wire and not note and cfg.server and cfg.code:
            self.connect()              # been here before

    @property
    def me(self):
        return self.app.settings.me

    @property
    def rules(self):
        return self.wire.rules if self.wire and self.wire.room else self.app.settings.rules

    @property
    def where(self):
        """Which of the three screens to show."""
        if not self.wire or not self.wire.been_on:
            return "door"
        return "hall" if self.wire.room is None else "room"

    # -- what the buttons do ------------------------------------------------------
    def connect(self):
        cfg, me = self.app.settings, self.me
        cfg.save()
        self.note, self.focus = "", None
        self.wire = net.Online(cfg.server, cfg.code, cfg.key, me[0].strip() or "Player 1", me[2], me[3])

    def disconnect(self, note=""):
        if self.wire:
            self.wire.close()
        self.wire, self.note, self.focus = None, note, None

    def leave(self):
        self.close()
        self.app.go_setup()

    def close(self):
        if self.wire:
            self.wire.leave()
            self.wire.close()

    def open_room(self):
        self.wire.create(self.app.settings.rules)

    def add_computer(self):
        """The computer players of the setup screen lend their dice."""
        paints = [(p[2], p[3]) for p in self.app.settings.players if p[1]] or [IVORY]
        body, pips = paints[sum(p[1] for p in self.wire.players) % len(paints)]
        self.wire.say(t="computer", body=body, pips=pips)

    def send(self):
        self.wire.talk(self.draft)
        self.draft = ""

    def update(self, dt):
        wire = self.wire
        if not wire:
            return
        wire.poll()
        wire.heard.clear()              # the chat is in full view
        wire.unread = 0
        try:
            while wire.stream:
                msg = wire.stream.popleft()
                wire.take(msg)
                if msg["t"] == "start":
                    self.app.go_table(wire)
                    return
        except (ValueError, KeyError, TypeError, IndexError, OverflowError):
            self.disconnect("The server sent something this version does not understand.")
            return
        if wire.ended:
            self.disconnect(wire.ended)

    # -- words both versions of the screens use ----------------------------------------
    @property
    def message(self):
        """What to tell the player at the bottom of the screen."""
        wire = self.wire
        if not wire:
            return self.note
        if not wire.on:
            return "Connection lost. Trying again…" if wire.been_on else "Connecting…"
        return wire.note

    @staticmethod
    def room_lines(room):
        """(who, state, button) for a line in the list of rooms."""
        n = len(room["names"])
        state = ("your seat is waiting" if room["mine"] else "game under way" if room["playing"]
                 else f"{n} player{'s' if n != 1 else ''}" if room["open"] else "full")
        return ", ".join(room["names"]), state, "Go back" if room["mine"] else "Join"

    def seat_note(self, i):
        wire = self.wire
        _, cpu, _, _, here = wire.players[i]
        return ("computer" if cpu else "away" if not here else "you" if i == wire.you
                else "runs the room" if i == wire.owner else "")

    # -- drawing -------------------------------------------------------------------
    def draw(self):
        ui = self.ui
        ui.screen.blit(self.app.backdrop("setup"), (0, 0))
        ui.text("Play online", 58, 74, "display", 56, CREAM)
        ui.text("Everyone plays at the same table, on PCs and phones, wherever they are.", 62, 128, "ui", 19, SOFT)
        where = self.where
        {"door": self.draw_door, "hall": self.draw_hall, "room": self.draw_room}[where]()
        if self.app.scene is self and self.message and self.where == where:
            ui.text(ui.fit(self.message, "bold", 18, 730), 940 if where == "room" else 1222, 746, "bold", 18,
                    BRASS, "midright")

    def draw_die(self, x, y, body, pips):
        img = dice3d.still(dice3d.FACE_UP[5], self.ui.px(28), body=body, pips=pips)
        self.ui.screen.blit(img, img.get_rect(center=self.ui.pt(x, y)))

    def draw_door(self):
        ui, me, cfg = self.ui, self.me, self.app.settings
        busy = self.wire is not None
        ui.text("You", 92, 212, "handb", 28, INK)
        ui.text("Name", 92, 272, "ui", 18, FADED)
        if not busy:
            if self.focus == "name":
                me[0] = ui.typing(me[0], 12)
            elif self.focus == "server":
                cfg.server = ui.typing(cfg.server, 100)
            elif self.focus == "code":
                cfg.code = ui.typing(cfg.code, 100)
            if ui.take((pygame.K_TAB,)):
                order = ["name", "server", "code"]
                self.focus = order[(order.index(self.focus) + 1) % 3] if self.focus else "name"
        self.draw_die(446, 272, me[2], me[3])
        hits = {"name": ui.field((160, 248, 254, 48), me[0], self.focus == "name", "Player 1")}
        for i, line in enumerate(("This is the first person in your player list. Dice",
                                  "colors come from the setup screen too.")):
            ui.text(line, 92, 334 + 25 * i, "ui", 17, INK)

        ui.text("Your server", 680, 214, "display", 26)
        ui.line(680, 246, 1180, 246, RULE, 2)
        ui.text("Address", 680, 284, "bold", 18)
        hits["server"] = ui.field((680, 304, 500, 48), cfg.server, self.focus == "server", "game.example.com")
        ui.text("Family code", 680, 392, "bold", 18)
        hits["code"] = ui.field((680, 412, 500, 48), cfg.code, self.focus == "code", "the words that let you in")
        ui.text("Whoever runs the server can tell you both. They are remembered", 680, 492, "ui", 17, PALE)
        ui.text("on this PC, so you type them only once.", 680, 517, "ui", 17, PALE)
        ready = bool(cfg.server.strip() and cfg.code.strip()) and not busy
        if ui.button((680, 556, 220, 54), "Connect", ready, True, 20, ENTER):
            self.connect()
            return
        clicked = next((name for name, hit in hits.items() if hit), None)
        if clicked or ui.click:
            self.focus = clicked
        if ui.button((58, 722, 160, 50), "Cancel" if busy else "Back", size=18, key=(pygame.K_ESCAPE,)):
            self.disconnect() if busy else self.leave()

    def draw_hall(self):
        ui, wire, me = self.ui, self.wire, self.me
        ui.text("You", 92, 212, "handb", 28, INK)
        self.draw_die(110, 272, me[2], me[3])
        ui.text(wire.hello["name"], 142, 270, "handb", 22, INK)
        ui.text("Open a room", 92, 366, "handb", 24, INK)
        for i, line in enumerate(("It uses the house rules from your setup screen. The",
                                  "others see it in their list and join you there. You",
                                  "can add computer players to it.")):
            ui.text(line, 92, 404 + 25 * i, "ui", 17, INK)
        ui.text("Rooms", 680, 214, "display", 26)
        ui.line(680, 246, 1180, 246, RULE, 2)
        if not wire.rooms:
            ui.text("No rooms yet. Open one and the others will see it here.", 680, 282, "ui", 18, PALE)
        for i, room in enumerate(wire.rooms[:7]):
            y = 284 + 56 * i
            who, state, label = self.room_lines(room)
            ui.text(ui.fit(who, "bold", 18, 380), 680, y - 10, "bold", 18)
            ui.text(state, 680, y + 13, "ui", 16, PALE)
            if ui.button((1080, y - 20, 100, 40), label, wire.on and (room["open"] or room["mine"]), True, 17):
                wire.join(room["room"])
        if ui.button((92, 484, 220, 54), "Open a room", wire.on, True, 20):
            self.open_room()
        elif ui.button((58, 722, 160, 50), "Back", size=18, key=(pygame.K_ESCAPE,)):
            self.leave()
        elif ui.button((230, 722, 210, 50), "Change name or server", size=17):
            self.disconnect()

    def draw_room(self):
        ui, wire = self.ui, self.wire
        ui.text("Players", 92, 212, "handb", 28, INK)
        n = len(wire.players)
        for i, (name, cpu, body, pips, _) in enumerate(wire.players):
            y = 264 + 58 * i
            self.draw_die(110, y, body, pips)
            ui.text(name, 142, y - 2, "handb", 21, INK)
            ui.line(92, y + 26, 568, y + 26, PAPER_LINE)
            ui.text(self.seat_note(i), 490 if wire.runs else 568, y, "ui", 17, FADED, "midright")
            if wire.runs and i != wire.you and ui.button((506, y - 20, 62, 40), "×", wire.on, size=22, ink=True):
                wire.say(t="kick", seat=i)
        if wire.runs and n < net.MAX_PLAYERS and ui.button((92, 632, 220, 46), "Add computer", wire.on, size=18, ink=True):
            self.add_computer()

        ui.text("Chat", 680, 214, "display", 26)
        ui.line(680, 246, 1180, 246, RULE, 2)
        if wire.chat:
            ui.chat(wire.chat, 680, 594, 500, 340, 18, CREAM, PALE)
        else:
            ui.text("Say hello while you wait.", 680, 282, "ui", 18, PALE)
        self.draft = ui.typing(self.draft, 200)
        ui.field((680, 610, 400, 48), self.draft, True, "Say something")
        if (ui.button((1090, 611, 90, 46), "Send", bool(self.draft.strip()) and wire.on, True, 17)
                or ui.take(ENTER) and self.draft.strip() and wire.on):
            self.send()
        if ui.button((58, 722, 160, 50), "Leave", size=18, key=(pygame.K_ESCAPE,)):
            wire.leave()
        elif ui.button((230, 722, 130, 50), "Scoring", size=18):
            self.app.overlay = "scoring"
        elif wire.runs:
            if ui.button((982, 716, 240, 60), "Start game", n > 1 and wire.on, True, 23):
                wire.say(t="start")
        elif not self.message:
            ui.text(f"Waiting for {wire.runner} to start…", 1222, 746, "bold", 20, BRASS, "midright")
