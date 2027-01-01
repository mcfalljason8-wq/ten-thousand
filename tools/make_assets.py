"""Generates every sound, texture and the icon. Only needed to change them; run from the project root."""
import os
import sys
import wave
from pathlib import Path

import numpy as np

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(Path(__file__).parent.parent))
import pygame  # noqa: E402

OUT = Path(__file__).parent.parent / "tenthousand" / "assets"
SR = 44100
rng = np.random.default_rng(10_000)


# ---- sound -----------------------------------------------------------------
def t(sec):
    return np.arange(int(SR * sec)) / SR


def save(name, x, peak=0.8):
    x = x / np.abs(x).max() * peak
    fade = min(400, len(x))
    x[-fade:] *= np.linspace(1, 0, fade)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as f:
        f.setparams((1, 2, SR, 0, "NONE", ""))
        f.writeframes((x * 32767).astype("<i2").tobytes())


def smooth(x, n):
    return np.convolve(x, np.ones(n) / n, "same")


def mix(length, parts):
    out = np.zeros(int(SR * length))
    for at, x in parts:
        i = int(at * SR)
        x = x[:max(0, len(out) - i)]
        out[i:i + len(x)] += x
    return out


def clack(pitch=1.0, body=0.5):
    """Hard plastic on felted wood: a few fast-dying ring modes, a click and a thud."""
    s = t(0.16)
    x = sum(a * np.sin(2 * np.pi * f * pitch * s + rng.uniform(0, 6)) * np.exp(-s * d)
            for f, a, d in ((1750, .7, 85), (2900, .5, 120), (4350, .35, 160), (6100, .2, 220)))
    x += smooth(rng.normal(size=len(s)), 3) * np.exp(-s * 420) * 0.9
    return x + body * np.sin(2 * np.pi * 165 * pitch * s) * np.exp(-s * 38)


def bell(freq, sec, decay=4.0):
    s = t(sec)
    return sum(a * np.sin(2 * np.pi * freq * r * s) * np.exp(-s * decay * k)
               for r, a, k in ((1, 1, 1), (2.0, .4, 1.6), (3.01, .22, 2.4), (5.4, .08, 4)))


def scratch(sec):
    s = t(sec)
    x = rng.normal(size=len(s))
    x = smooth(x, 4) - smooth(x, 22)
    return x * np.sin(np.pi * s / sec) ** 0.6 * (0.6 + 0.4 * np.sin(2 * np.pi * 31 * s))


def brass(freq, sec, bright=1.0):
    """A few trumpets: many overtones that open up, a little out of tune with each other."""
    s, x = t(sec), 0
    for off in (.997, 1, 1.004):
        turn = 2 * np.pi * np.cumsum(freq * off * (1 + .004 * np.sin(2 * np.pi * 5.5 * s) * np.minimum(1, s * 3))) / SR
        x = x + sum(np.sin(k * turn) / k * np.exp(-k * .22 / bright * (1 + 2 * np.exp(-s * 25))) for k in range(1, 13))
    return x * np.minimum(1, s / .025) * np.minimum(1, (sec - s) / .09).clip(0)


def show():
    """For the introduction of the players and for the podium."""
    s = t(.5)
    air = rng.normal(size=len(s))
    low, high = smooth(air, 60) * 5, smooth(air, 7)
    save("whoosh", (low * (1 - s / .5) + high * s / .5) * np.sin(np.pi * (s / .5) ** 1.6) ** 2, .5)
    s = t(1.1)
    drop = 2 * np.pi * np.cumsum(38 + 120 * np.exp(-s * 16)) / SR
    crack = smooth(rng.normal(size=len(s)), 3) * np.exp(-s * 38) * .8 + smooth(rng.normal(size=len(s)), 40) * np.exp(-s * 7) * 1.6
    save("slam", np.tanh(1.8 * (np.sin(drop) * np.exp(-s * 3.6) * 1.3 + crack)), .9)
    ding = bell(1180, 1.2, 4.5) + .6 * bell(1773, 1.2, 6) + .35 * bell(2710, 1.2, 11)
    save("ring", mix(1.7, [(0, ding), (.2, ding), (.4, ding * 1.2)]), .5)
    hits, at = [], 0.0
    while at < 1.4:
        n = t(.13)
        skin = np.sin(2 * np.pi * 176 * n) * np.exp(-n * 34) + smooth(rng.normal(size=len(n)), 2) * np.exp(-n * 30) * .55
        hits.append((at, skin * rng.uniform(.75, 1) * (.25 + .75 * (at / 1.4) ** 1.5)))
        at += .047
    save("drums", mix(1.5, hits), .65)
    tune = [(0, 392, .16), (.17, 392, .16), (.34, 392, .16), (.51, 523, .5), (1.05, 466, .3), (1.38, 523, 1.5)]
    chord = {523: (392, 659), 466: (349, 587), 392: (330,)}
    save("fanfare", mix(3.0, [(at, brass(f, sec) + sum(.55 * brass(g, sec, .8) for g in chord[f])) for at, f, sec in tune]), .6)
    s = t(3.6)
    roar = sum(a * smooth(rng.normal(size=len(s)), n) * (1 + .3 * np.sin(2 * np.pi * f * s + p))
               for a, n, f, p in ((2.2, 28, .9, 0), (1.5, 14, 1.7, 1), (.35, 5, 2.3, 2)))
    claps = np.zeros(len(s))
    for at in rng.uniform(0, 3.4, 900):
        n = t(.022)
        i = int(at * SR)
        claps[i:i + len(n)] += smooth(rng.normal(size=len(n)), int(rng.integers(3, 9))) * np.exp(-n * 190) * rng.uniform(.3, 1.4)
    save("crowd", (roar * .35 + claps * .8) * np.minimum(1, s / .25) * np.minimum(1, (3.6 - s) / 1.6), .5)


def poker():
    """Clay chips landing on each other, and knuckles on the table."""
    def clay(pitch):
        s = t(.07)
        x = sum(a * np.sin(2 * np.pi * f * pitch * s) * np.exp(-s * d) for f, a, d in ((3300, .6, 110), (5200, .5, 150), (7400, .3, 210)))
        return x + smooth(np.random.default_rng(int(pitch * 1000)).normal(size=len(s)), 2) * np.exp(-s * 330) * .8
    save("chips", mix(.42, [(at, clay(p) * a) for at, p, a in
                            ((0, 1, .8), (.045, 1.12, .6), (.085, .94, .9), (.13, 1.2, .5), (.19, 1.04, .7), (.27, 1.15, .35))]), .4)
    n = t(.12)
    rap = np.sin(2 * np.pi * 190 * n) * np.exp(-n * 42) + .5 * np.sin(2 * np.pi * 410 * n) * np.exp(-n * 70)
    save("knock", mix(.32, [(0, rap), (.13, rap * .85)]), .55)


def hello():
    """Someone is at the door."""
    save("hello", mix(1.9, [(0, bell(988, 1.2, 3.2)), (.34, bell(784, 1.5, 2.6)), (.68, bell(1175, 1.2, 3.4) * .5)]), 0.75)


def bones(sec=2.5, circles=3.0, density=70, slide=.14, pitch=1.0, seed=28):
    """Dominoes shuffled face down on a wooden table: many small knocks, tiles sliding, and the table humming
    along, all of it swelling with every circle of the hand."""
    own, s = np.random.default_rng(seed), t(sec)
    hand = np.minimum(1, s / .18) * np.clip((sec - .25 - s) / .45, 0, 1) ** .7
    push = hand * (.45 + .55 * np.sin(np.pi * circles * s / (sec - .3)) ** 2)
    x = np.zeros(len(s))
    for at in np.sort(own.uniform(0, sec - .12, int(density * sec * 1.6))):
        force = push[int(at * SR)]
        if own.random() > force:
            continue
        n, p = t(.05), pitch * own.uniform(.78, 1.28)
        knock = sum(a * own.uniform(.5, 1.2) * np.sin(2 * np.pi * f * p * n + own.uniform(0, 6)) * np.exp(-n * d)
                    for f, a, d in ((1450, .7, 260), (2380, .8, 340), (3900, .6, 460), (6200, .35, 600)))
        knock += smooth(own.normal(size=len(n)), 4) * np.exp(-n * 700) * .7 + .5 * np.sin(2 * np.pi * 240 * p * n) * np.exp(-n * 90)
        i = int(at * SR)
        size = len(x[i:i + len(n)])
        x[i:i + size] += (knock * force * min(3, own.lognormal(-.7, .6)))[:size]
    air = own.normal(size=len(s))
    grit = 1 + .5 * smooth(own.normal(size=len(s)), 900) * 30         # never quite even
    x += slide * (smooth(air, 9) - smooth(air, 40)) * push * grit
    x += slide * 2.2 * (smooth(air, 110) - smooth(air, 700)) * push
    room = own.normal(size=int(SR * .16)) * np.exp(-t(.16) * 38)        # a little of the room around it
    wet = np.fft.irfft(np.fft.rfft(x, 2 * len(x)) * np.fft.rfft(smooth(room, 5), 2 * len(x)))[:len(x)]
    x = x + .1 * wet / np.abs(wet).max() * np.abs(x).max()
    return np.tanh(x / (4.5 * np.sqrt((x ** 2).mean())))        # no single knock far above the rest


def dominoes():
    save("bones", bones(), .75)


def sounds():
    for i in range(6):
        save(f"clack{i}", clack(rng.uniform(0.82, 1.2), rng.uniform(.5, .9)))
    save("shake", mix(0.62, [(at, clack(rng.uniform(.7, 1.0), .25) * rng.uniform(.3, 1))
                             for at in np.sort(rng.uniform(0, .5, 26))]), 0.6)
    save("pick", clack(1.25, .2)[:3500], 0.4)
    save("tap", clack(.6, .8)[:3500], 0.35)
    save("bank", mix(0.95, [(0, scratch(.14) * .6), (.17, scratch(.2) * .6),
                            (.40, bell(1046, .5, 7) * .28), (.47, bell(1568, .45, 7) * .25)]), 0.55)
    s = t(0.7)
    slide = np.cumsum(np.interp(s, [0, .7], [210, 82])) * 2 * np.pi / SR
    save("bust", (np.sin(slide) + .35 * np.sin(2 * slide) + .15 * np.sin(3 * slide))
         * np.exp(-s * 4.2), 0.6)
    save("hot", mix(1.1, [(i * .075, bell(f, .8, 5)) for i, f in
                          enumerate((523, 659, 784, 1046, 1318))]), 0.5)
    save("final", mix(2.2, [(0, bell(392, 2.0, 2.2)), (.38, bell(392, 1.8, 2.2))]), 0.6)
    show()
    poker()
    hello()
    dominoes()
    win = [(0, 523), (.15, 659), (.3, 784), (.45, 1046), (.75, 784), (.9, 1046), (.9, 1318), (.9, 1568)]
    save("win", mix(2.6, [(at, bell(f, 1.7, 3)) for at, f in win]), 0.6)


# ---- pictures ----------------------------------------------------------------
def blur1(a, n, axis):
    k = np.ones(n) / n
    pad = [(n, n) if ax == axis else (0, 0) for ax in range(a.ndim)]
    b = np.apply_along_axis(lambda v: np.convolve(v, k, "same"), axis, np.pad(a, pad, "wrap"))
    return np.take(b, range(n, b.shape[axis] - n), axis=axis)


def norm(a):
    return (a - a.mean()) / a.std()


def save_img(name, rgb):
    arr = np.clip(rgb, 0, 255).astype("uint8").swapaxes(0, 1)
    pygame.image.save(pygame.surfarray.make_surface(arr), str(OUT / name))


def textures():
    # Walnut planks: long streaks along x, one tone shift per board.
    h, w = 900, 1440
    grain = norm(blur1(blur1(rng.normal(size=(h, w)), 260, 1), 2, 0))
    broad = norm(blur1(blur1(rng.normal(size=(h, w)), 500, 1), 14, 0))
    tone = .5 * grain + .8 * broad
    boards = 6
    size = h // boards
    for b in range(boards):
        tone[b * size:(b + 1) * size] += rng.normal() * .7
    k = 1 + tone[..., None] * .085
    for b in range(1, boards):
        k[b * size - 1:b * size + 1] *= .5
        k[b * size + 1:b * size + 2] *= 1.15
    save_img("wood.jpg", np.array([74, 47, 34]) * k)
    n = 512
    felt = norm(rng.normal(size=(n, n))) * .5 + norm(blur1(blur1(rng.normal(size=(n, n)), 5, 0), 3, 1))
    save_img("felt.png", np.array([24, 84, 80]) * (1 + felt[..., None] * .05))


def icon():
    from tenthousand import dice3d
    big = pygame.Surface((256, 256), pygame.SRCALPHA)
    r = dice3d.mul(dice3d.rot((0, 0, 1), .62), dice3d.FACE_UP[5])
    die = dice3d.render(r, 150, tilt=.75)
    big.blit(die, die.get_rect(center=(128, 128)))
    pygame.image.save(big, str(OUT / "icon.png"))
    from PIL import Image
    Image.open(OUT / "icon.png").save(OUT / "icon.ico", sizes=[(s, s) for s in (16, 32, 48, 64, 128, 256)])


if __name__ == "__main__":
    pygame.init()
    pygame.display.set_mode((64, 64))
    OUT.mkdir(exist_ok=True)
    steps = {"sounds": sounds, "textures": textures, "icon": icon, "poker": poker, "hello": hello}
    for step in sys.argv[1:] or steps:      # e.g. "make_assets.py icon" for just one
        steps[step]()
