"""The phone version in a window on a PC, to try its screens without a phone.

    python tools/phone.py                 play with the mouse; Esc is the Back button

Text uses the phone's fonts where they are part of the app, and Segoe UI for the rest.
"""
import math
import os
import sys
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import pygame  # noqa: E402

from tenthousand import dice3d  # noqa: E402
from tenthousand.domino import TILES  # noqa: E402
from tenthousand.domino_table import Bones  # noqa: E402
from tenthousand.rummy_table import Art  # noqa: E402

FONTS = ROOT / "android/app/src/main/assets/fonts"
FILES = {"display": FONTS / "CrimsonText-Bold.ttf", "hand": FONTS / "Kalam-Regular.ttf",
         "handb": FONTS / "Kalam-Bold.ttf", "ui": Path("C:/Windows/Fonts/segoeui.ttf"),
         "bold": Path("C:/Windows/Fonts/seguisb.ttf")}


def color(text):
    v = int(text, 16)
    return v >> 16 & 255, v >> 8 & 255, v & 255, v >> 24


class Platform:
    def __init__(self):
        self.fonts, self.log = {}, []
        self.asked, self.skins = None, {}
        self.bones = Bones(self)
        self.s, self.cards = 1, Art(self)       # which wants to know a scale and fonts

    def font(self, name, size):
        key = name, max(4, round(size))
        if key not in self.fonts:
            self.fonts[key] = pygame.font.Font(str(FILES[name]) if FILES[name].exists() else None, key[1])
        return self.fonts[key]

    def width(self, text, font):
        return self.font(font, 100).size(text)[0]

    def skin(self, name, path):
        self.skins[name] = pygame.image.load(path)
        return True

    def emoji(self, name, path):
        self.skins[name] = pygame.image.load(path)
        return True

    def ready(self, path):
        self.log.append(("ready", Path(path).name))

    def sound(self, path, volume):
        self.log.append(("sound", Path(path).name))

    def play(self, name, volume):
        self.log.append(name)

    def buzz(self, strong):
        pass

    def ask(self, title, text, limit, secret):
        self.asked = title, text, limit

    def leave(self):
        self.log.append("leave")

    def install(self, file):
        self.log.append(("install", Path(file).read_bytes()))

    def paint(self, screen, commands):
        art = pygame.image.load(str(ROOT / "tenthousand/assets/wood.jpg"))
        for line in commands.split("\n"):
            kind, *a = line.split("\t")
            if kind == "W":
                w, h = screen.get_size()
                k = max(w / art.get_width(), h / art.get_height())
                screen.blit(pygame.transform.smoothscale(
                    art, (math.ceil(art.get_width() * k), math.ceil(art.get_height() * k))), (0, 0))
            elif kind == "V":
                veil = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
                veil.fill(color(a[0]))
                screen.blit(veil, (0, 0))
            elif kind == "Y":
                at = [float(v) for v in a[1:]]
                pygame.draw.polygon(screen, color(a[0])[:3], list(zip(at[::2], at[1::2])))
            elif kind == "G":
                x, y, r = map(float, a[:3])
                *c, strength = color(a[3])
                small = pygame.Surface((32, 32), pygame.SRCALPHA)
                for i in range(32):
                    for k in range(32):
                        far = max(0, 1 - math.hypot(i - 15.5, k - 15.5) / 15.5)
                        small.set_at((i, k), (*c, int(strength * far * far)))
                img = pygame.transform.smoothscale(small, (round(2 * r),) * 2)
                screen.blit(img, img.get_rect(center=(x, y)))
            elif kind == "I":
                x, y, w, scale, turn = map(float, a[:5])
                art = self.skins[a[7]] if a[7] else None
                if a[6] == "cards":
                    img = self.cards.make(None, round(w), art)
                else:
                    shape = art.get_width() / art.get_height()
                    wide = w * min(1.12, max(.8, math.sqrt(shape)))
                    img = pygame.transform.smoothscale(art, (round(wide), round(wide / shape)))
                img = pygame.transform.rotozoom(img, turn, scale)
                img.set_alpha(int(a[5]))
                screen.blit(img, img.get_rect(center=(x, y)))
            elif kind in "BFP":
                x, y, w, h = map(float, a[:4])
                r = pygame.Rect(round(x), round(y), max(1, round(w)), max(1, round(h)))
                if kind == "B":
                    rad, fill, edge, wide = float(a[4]), color(a[5]), a[6], float(a[7])
                    s = pygame.Surface(r.size, pygame.SRCALPHA)
                    pygame.draw.rect(s, fill, s.get_rect(), border_radius=round(rad))
                    if edge != "0":
                        pygame.draw.rect(s, color(edge), s.get_rect(), max(1, round(wide)), round(rad))
                    screen.blit(s, r)
                else:
                    k = float(a[4])
                    outer, inner = ((104, 65, 44), (24, 84, 80)) if kind == "F" else ((240, 230, 205),) * 2
                    pygame.draw.rect(screen, outer, r, border_radius=round((22 if kind == "F" else 6) * k))
                    if kind == "F":
                        pygame.draw.rect(screen, inner, r.inflate(-28 * k, -28 * k), border_radius=round(12 * k))
                    else:
                        pygame.draw.rect(screen, (150, 48, 40), (r.x, r.y, r.w, 16 * k))
            elif kind == "L":
                x1, y1, x2, y2 = map(float, a[:4])
                pygame.draw.line(screen, color(a[4]), (x1, y1), (x2, y2), max(1, round(float(a[5]))))
            elif kind == "T":
                c = color(a[4])
                img = self.font(a[2], float(a[3])).render(a[6], True, c[:3])
                img.set_alpha(c[3])
                at = round(float(a[0])), round(float(a[1]))
                screen.blit(img, img.get_rect(**{("midleft", "center", "midright")[int(a[5])]: at}))
            elif kind == "C":
                x, y, w, share = map(float, a[:4])
                img = self.cards.get(None if a[4] == "-1" else int(a[4]), max(8, w), a[6]).copy()
                img = pygame.transform.smoothscale(img, (max(1, round(img.get_width() * share)), img.get_height()))
                img.set_alpha(110 if a[5] == "1" else 255)
                screen.blit(img, img.get_rect(midtop=(round(x), round(y))))
            elif kind == "D":
                x, y, side = map(float, a[:3])
                m = [float(v) for v in a[3:12]]
                img = dice3d.render((m[:3], m[3:6], m[6:]), side, body=color(a[12])[:3], pips=color(a[13])[:3],
                                    skin=self.skins[a[15]] if a[15] else None)
                if a[14] == "1":
                    img.fill((150, 158, 160, 255), special_flags=pygame.BLEND_RGBA_MULT)
                screen.blit(img, img.get_rect(center=(x, y)))
            elif kind == "N":
                x, y, w, h = (round(float(v)) for v in a[:4])
                banner = self.skins[a[7]] if a[7] else pygame.image.load(str(ROOT / f"tenthousand/assets/banner-{a[5]}.jpg"))
                screen.blit(pygame.transform.smoothscale(banner, (w, h)), (x, y))
            elif kind == "M":
                x, y, w, turn, share = map(float, a[:5])
                ends, body, pip = (int(a[5]), int(a[6])), color(a[7])[:3], color(a[10])[:3]
                back = ends[0] < 0
                img = self.bones.make(None if back else TILES.index(ends), max(4, round(w)), body, pip, body, self.skins[a[14]] if a[14] else None)
                img = pygame.transform.rotozoom(pygame.transform.smoothscale(img, (max(1, round(img.get_width() * share)), img.get_height())), turn, 1)
                img.set_alpha(int(a[12]))
                screen.blit(img, img.get_rect(center=(x, y)))
            elif kind == "E":
                x, y, w = map(float, a[:3])
                art, (column, row, across, down) = self.skins[a[7]], map(int, a[3:7])
                n = art.get_width() // across
                assert art.get_height() // down == n
                img = pygame.transform.smoothscale(art.subsurface((column * n, row * n, n, n)).convert_alpha(), (max(1, round(w)),) * 2)
                screen.blit(img, img.get_rect(center=(x, y)))
            elif kind == "S":
                x, y, side, soft = map(float, a)
                img = dice3d.shadow(max(8, int(side) // 4 * 4), int(soft))
                screen.blit(img, img.get_rect(center=(x, y)))
            else:
                raise ValueError(f"unknown command {line!r}")


def main():
    from tenthousand import mobile
    pygame.display.init()
    pygame.font.init()
    size = 432, 936
    screen = pygame.display.set_mode(size)
    platform = Platform()
    phone = mobile.start(platform, Path(os.environ.get("TEMP", ".")) / "tenthousand-phone", False)
    clock, press = pygame.time.Clock(), None
    while "leave" not in platform.log:
        events = []
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                return
            if e.type == pygame.MOUSEBUTTONDOWN:
                press = e.pos
                events.append("down {} {}".format(*e.pos))
            elif e.type == pygame.MOUSEMOTION and press:
                events.append("move {} {}".format(*e.pos))
            elif e.type == pygame.MOUSEBUTTONUP and press:
                events.append("tap {} {}".format(*press) if math.dist(press, e.pos) < 14 else "up")
                press = None
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
                events.append("back")
        platform.paint(screen, phone.tick(clock.tick(60) / 1000, *size, 0, 0, "\n".join(events)))
        if platform.asked:
            title, text, _ = platform.asked
            platform.asked = None
            print(f"{title} [{text}]: ", end="", flush=True)
            phone.tick(0, *size, 0, 0, "text " + input())
        pygame.display.flip()


if __name__ == "__main__":
    main()
