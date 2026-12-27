"""Screens for hosting and joining a network game."""
import pygame

from . import VERSION, dice3d, net, update
from .ui import BRASS, CREAM, FADED, INK, PAPER_LINE, SOFT

PALE = (158, 196, 188)
ENTER = (pygame.K_RETURN, pygame.K_KP_ENTER)


class Lobby:
    def __init__(self, app, wire=None, note=""):
        self.app, self.ui = app, app.ui
        self.wire = wire                # None until hosting or joining
        self.note = note
        self.focus = None
        self.address = ""
        self.finder = None if wire else net.Finder()
        pygame.key.set_repeat(400, 40)

    # -- moving between states ---------------------------------------------------
    @property
    def me(self):
        """The first person in the player list."""
        players = self.app.settings.players
        return next((p for p in players if not p[1]), players[0])

    def host(self):
        cfg = self.app.settings
        cfg.save()
        players = [[p[0].strip() or f"Player {i + 1}", *p[1:]] for i, p in enumerate(cfg.players)]
        try:
            self.wire = net.Host(players, cfg.rules)
        except OSError:
            self.note = "Could not start hosting. Is another copy of the game already hosting?"
            return
        self.stop_looking()

    def join(self, address):
        self.app.settings.save()
        me = self.me
        self.note = ""
        self.wire = net.Client(address, me[0].strip() or "Player 1", me[2], me[3])

    def stop_looking(self):
        self.note, self.focus = "", None
        if self.finder:
            self.finder.close()
            self.finder = None

    def disconnect(self, note=""):
        if self.wire:
            self.wire.close()
        self.wire, self.note = None, note
        if self.finder is None:
            self.finder = net.Finder()

    def leave(self):
        self.disconnect()
        self.stop_looking()
        self.app.go_setup()

    def close(self):
        if self.wire:
            self.wire.close()
        self.stop_looking()

    def update(self, dt):
        wire = self.wire
        if not wire:
            return
        wire.poll()
        if wire.is_host:
            return
        while wire.stream:
            msg = wire.stream.popleft()
            if msg["t"] in ("lobby", "start"):
                try:
                    wire.load(msg)
                except (ValueError, KeyError, TypeError, IndexError, OverflowError):
                    self.disconnect("The host sent something this version does not understand.")
                    return
                self.stop_looking()
                if msg["t"] == "start":
                    self.app.go_table(wire)
                    return
        if wire.ended:
            self.disconnect(wire.ended)
        elif wire.package:
            self.install()

    def install(self):
        """Check a downloaded update, then swap it in and restart into the host's game."""
        wire = self.wire
        if not update.newer(update.check(wire.package), VERSION):
            self.disconnect("That update is not genuine, so it was not installed.")
            return
        problem = update.install(wire.package, wire.address)
        if problem:
            self.disconnect(problem)
        else:
            self.disconnect()
            self.app.running = False

    # -- drawing -------------------------------------------------------------------
    def draw(self):
        ui = self.ui
        ui.screen.blit(self.app.backdrop("setup"), (0, 0))
        ui.text("Network play", 58, 74, "display", 56, CREAM)
        ui.text("One PC hosts and the others join. Everyone plays at the same table.", 62, 128, "ui", 19, SOFT)
        if self.wire and self.wire.players:
            self.draw_room()
        elif self.wire and not self.wire.is_host and self.wire.offer:
            self.draw_offer()
        else:
            self.draw_find()

    def draw_offer(self):
        ui, wire = self.ui, self.wire
        version, size = wire.offer
        ui.text("Update needed", 92, 212, "handb", 28, INK)
        for i, (what, value) in enumerate((("Host", wire.address), ("Host’s version", version),
                                           ("Your version", VERSION), ("Download", f"{size / 1e6:.0f} MB"))):
            ui.text(what, 92, 276 + 42 * i, "ui", 19, FADED)
            ui.text(ui.fit(value, "bold", 20, 300), 568, 276 + 42 * i, "bold", 20, INK, "midright")
            ui.line(92, 297 + 42 * i, 568, 297 + 42 * i, PAPER_LINE)
        ui.text("What happens", 680, 214, "display", 26)
        ui.line(680, 246, 1180, 246, (44, 112, 106), 2)
        for i, line in enumerate(("The new version is copied from the host’s PC.",
                                  "It is checked to be a genuine copy of this game.",
                                  "The game restarts and joins the host again.",
                                  "Your players, colors, rules and records are kept.")):
            ui.text(line, 680, 284 + 40 * i, "ui", 19)
        if wire.got is None:
            # No keyboard shortcut: installing a program should take a deliberate click.
            if ui.button((92, 484, 230, 54), "Update and join", True, True, 20):
                wire.fetch()
        else:
            share = len(wire.got) / size
            ui.box((92, 496, 476, 26), (222, 211, 184), 13)
            ui.box((92, 496, max(26, 476 * share), 26), BRASS, 13)
            ui.text(f"Copying… {100 * share:.0f}%", 92, 546, "ui", 18, INK)
        if ui.button((58, 722, 160, 50), "Not now" if wire.got is None else "Cancel", size=18,
                     key=(pygame.K_ESCAPE,)):
            self.disconnect()

    def draw_find(self):
        ui, me = self.ui, self.me
        busy = self.wire is not None
        ui.text("You", 92, 212, "handb", 28, INK)
        ui.text("Name", 92, 272, "ui", 18, FADED)
        if self.focus == "name":
            me[0] = ui.typing(me[0], 12)
        img = dice3d.still(dice3d.FACE_UP[5], ui.px(28), body=me[2], pips=me[3])
        ui.screen.blit(img, img.get_rect(center=ui.pt(446, 272)))
        name = ui.field((160, 248, 254, 48), me[0], self.focus == "name", "Player 1")
        ui.text("Host a game", 92, 366, "handb", 24, INK)
        for i, line in enumerate(("Your player list and house rules from the setup screen",
                                  "are used. Others join you here. If Windows asks, allow",
                                  "the game on private networks.")):
            ui.text(line, 92, 404 + 25 * i, "ui", 17, INK)
        if ui.button((92, 484, 220, 54), "Host a game", not busy, True, 20):
            self.host()
            return

        ui.text("Games on your network", 680, 214, "display", 26)
        ui.line(680, 246, 1180, 246, (44, 112, 106), 2)
        games = self.finder.games()[:5] if self.finder else []
        if not games:
            ui.text("Looking for games…", 680, 282, "ui", 18, PALE)
        for i, g in enumerate(games):
            y = 284 + 54 * i
            ui.text(f"{g['name']}’s game", 680, y, "bold", 19)
            state = (f"version {g['version']}" if not g["same"] else "started or full" if not g["open"]
                     else f"{g['players']} player{'s' if g['players'] != 1 else ''}")
            ui.text(state, 1060, y, "ui", 17, PALE, "midright")
            if ui.button((1080, y - 20, 100, 40), "Update" if g["update"] else "Join",
                         (g["update"] or g["same"] and g["open"]) and not busy, True, 17):
                self.join(g["address"])
                return
        ui.text("Or join by address", 680, 574, "bold", 18)
        if self.focus == "address":
            self.address = ui.typing(self.address, 60)
        address = ui.field((680, 596, 380, 48), self.address, self.focus == "address", "192.168.1.20")
        go = self.focus == "address" and ui.take(ENTER)
        if (ui.button((1080, 597, 100, 46), "Join", bool(self.address.strip()) and not busy, True, 17)
                or go and self.address.strip() and not busy):
            self.join(self.address)
            return
        if name or address:
            self.focus = "name" if name else "address"
        elif ui.click:
            self.focus = None
        note = "Connecting…" if busy else self.note
        if note:
            ui.text(ui.fit(note, "bold", 18, 900), 1222, 746, "bold", 18, BRASS, "midright")
        if ui.button((58, 722, 160, 50), "Cancel" if busy else "Back", size=18, key=(pygame.K_ESCAPE,)):
            self.disconnect() if busy else self.leave()

    def draw_room(self):
        ui, wire = self.ui, self.wire
        ui.text("Players", 92, 212, "handb", 28, INK)
        if wire.is_host and wire.updating:
            ui.text("a PC is updating…", 568, 216, "hand", 16, FADED, "midright")
        remove = None
        for i, (name, cpu, body, pips) in enumerate(wire.players):
            y = 270 + 62 * i
            img = dice3d.still(dice3d.FACE_UP[5], ui.px(28), body=body, pips=pips)
            ui.screen.blit(img, img.get_rect(center=ui.pt(110, y)))
            ui.text(name, 142, y - 2, "handb", 21, INK)
            ui.line(92, y + 27, 568, y + 27, PAPER_LINE)
            if wire.is_host:
                what = "computer" if cpu else "this PC" if wire.owns(i) else "network"
                if ui.button((506, y - 21, 62, 42), "×", len(wire.players) > 1, size=22, ink=True):
                    remove = i
            else:
                what = "computer" if cpu else "you" if wire.owns(i) else "host" if i == 0 else ""
            ui.text(what, 490 if wire.is_host else 568, y, "ui", 17, FADED, "midright")
        if remove is not None:
            wire.remove(remove)
        from .app import scoring_lines
        rules = wire.rules
        ui.text("House rules" if rules.house else "Standard rules", 680, 210, "display", 26)
        ui.line(680, 236, 1180, 236, (44, 112, 106), 2)
        for i, (what, points) in enumerate(scoring_lines(rules)):
            ui.text(what, 680, 260 + 32 * i, "ui", 17)
            ui.text(points, 1180, 260 + 32 * i, "bold", 17, PALE, "midright")
        if ui.button((58, 722, 160, 50), "Stop hosting" if wire.is_host else "Leave", size=18,
                     key=(pygame.K_ESCAPE,)):
            self.disconnect()
        elif wire.is_host:
            address = net.my_address() + ("" if wire.port == net.PORT else f":{wire.port}")
            ui.text("Others can join at", 250, 736, "ui", 17, SOFT)
            ui.text(address, 250, 762, "bold", 20, BRASS)
            if ui.button((982, 716, 240, 60), "Start game", len(wire.players) > 1, True, 23, ENTER):
                wire.start()
                self.app.go_table(wire)
        else:
            ui.text("Waiting for the host to start…", 1222, 746, "bold", 20, BRASS, "midright")
