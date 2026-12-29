"""Software-rendered rounded dice, plus the motion of a throw.

World axes: x right, y away from the player, z up. The camera looks down from
the player's side, tilted off vertical by TILT.
"""
import math
import random
from functools import lru_cache

import pygame

TILT = 0.42
SS = 2                      # supersampling
ROUND = 0.30                # edge radius as a fraction of the half side
IVORY = (244, 236, 217)
PIP = (38, 30, 34)
_l = math.sqrt(.45 ** 2 + .35 ** 2 + .82 ** 2)
LIGHT = (-.45 / _l, .35 / _l, .82 / _l)

IDENT = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def mul(a, b):
    return tuple(tuple(a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j]
                       for j in range(3)) for i in range(3))


def rot(axis, angle):
    x, y, z = axis
    n = math.sqrt(x * x + y * y + z * z) or 1
    x, y, z = x / n, y / n, z / n
    c, s = math.cos(angle), math.sin(angle)
    k = 1 - c
    return ((c + x * x * k, x * y * k - z * s, x * z * k + y * s),
            (y * x * k + z * s, c + y * y * k, y * z * k - x * s),
            (z * x * k - y * s, z * y * k + x * s, c + z * z * k))


_Q = math.pi / 2
# Rotation that brings each face to the top. Opposite faces add to seven.
FACE_UP = {1: IDENT, 6: rot((1, 0, 0), math.pi), 2: rot((1, 0, 0), -_Q),
           5: rot((1, 0, 0), _Q), 3: rot((0, 1, 0), -_Q), 4: rot((0, 1, 0), _Q)}
# Face -> (normal, u, v) in the die's own frame.
_FACES = {1: ((0, 0, 1), (1, 0, 0), (0, 1, 0)), 6: ((0, 0, -1), (0, 1, 0), (1, 0, 0)),
          2: ((0, -1, 0), (1, 0, 0), (0, 0, 1)), 5: ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
          3: ((1, 0, 0), (0, 1, 0), (0, 0, 1)), 4: ((-1, 0, 0), (0, 0, 1), (0, 1, 0))}
_D = .46
_PIPS = {1: [(0, 0)], 2: [(-_D, -_D), (_D, _D)], 3: [(-_D, -_D), (0, 0), (_D, _D)],
         4: [(x, y) for x in (-_D, _D) for y in (-_D, _D)],
         5: [(x, y) for x in (-_D, _D) for y in (-_D, _D)] + [(0, 0)],
         6: [(x, y) for x in (-_D, _D) for y in (-_D, 0, _D)]}


def _mesh():
    """Rounded cube of half side 1, as (vertices, [(4 vertex indices, normal)])."""
    flat = 1 - ROUND
    steps = [-1, -1 + ROUND * .42, -flat, flat, 1 - ROUND * .42, 1]
    verts, quads = [], []
    for n, u, v in _FACES.values():
        base = len(verts)
        normals = []
        for a in steps:
            for b in steps:
                p = [n[i] + a * u[i] + b * v[i] for i in range(3)]
                inner = [max(-flat, min(flat, c)) for c in p]
                d = [p[i] - inner[i] for i in range(3)]
                size = math.sqrt(sum(c * c for c in d))
                d = [c / size for c in d]
                normals.append(d)
                verts.append(tuple(inner[i] + ROUND * d[i] for i in range(3)))
        for i in range(5):
            for j in range(5):
                ids = (i * 6 + j, i * 6 + j + 1, i * 6 + j + 7, i * 6 + j + 6)
                m = [sum(normals[k][c] for k in ids) for c in range(3)]
                size = math.sqrt(sum(c * c for c in m))
                quads.append((tuple(base + k for k in ids), tuple(c / size for c in m)))
    return verts, quads


def _dedupe(verts, quads):
    index, unique = {}, []
    for v in verts:
        key = tuple(round(c, 6) for c in v)
        if key not in index:
            index[key] = len(unique)
            unique.append(v)
    where = [index[tuple(round(c, 6) for c in v)] for v in verts]
    return unique, [(tuple(where[i] for i in ids), n) for ids, n in quads]


_VERTS, _QUADS = _dedupe(*_mesh())


def _pip_rings(face, rim=1.12):
    """[(rim outline, pip outline)] for a face, in the die's own frame."""
    n, u, v = _FACES[face]
    rad = .24 if face == 1 else .165
    circle = [(math.cos(i * math.pi / 8), math.sin(i * math.pi / 8)) for i in range(16)]
    return [tuple([tuple(n[i] + (pu + cu * rad * k) * u[i] + (pv + cv * rad * k) * v[i]
                         for i in range(3)) for cu, cv in circle] for k in (rim, 1.0))
            for pu, pv in _PIPS[face]]


_RINGS = [(_FACES[f][0], _pip_rings(f)) for f in _FACES]
_WIDE = [(_FACES[f][0], _pip_rings(f, 1.3)) for f in _FACES]      # on a picture
_BY_NORMAL = {axes[0]: axes for axes in _FACES.values()}


SKIN = .84                  # how much of a face a picture covers


def light_color(color):
    return .3 * color[0] + .59 * color[1] + .11 * color[2] > 120


@lru_cache(maxsize=24)
def _sized(skin, side):
    return pygame.transform.smoothscale(skin, (side, side))


def _paste(surf, skin, x, y, ux, uy, vx, vy, lit):
    """Lay a square picture on a face: its middle at x, y, and from there to its right and lower
    edge on screen. Any such mapping is a turn, a stretch and another turn."""
    e, f, g, h = (ux + vy) / 2, (ux - vy) / 2, (uy + vx) / 2, (uy - vx) / 2
    q, p = math.hypot(e, h), math.hypot(f, g)
    a1, a2 = math.atan2(g, f), math.atan2(h, e)
    side = max(4, round((q + p) * 2))
    img = pygame.transform.rotate(_sized(skin, side), -math.degrees((a2 - a1) / 2))
    thin = max(1, round(img.get_height() * abs(q - p) / (q + p)))
    img = pygame.transform.scale(img, (img.get_width(), thin))
    img = pygame.transform.rotate(img, -math.degrees((a2 + a1) / 2))
    img.fill((int(255 * lit),) * 3 + (255,), special_flags=pygame.BLEND_RGBA_MULT)
    surf.blit(img, img.get_rect(center=(round(x), round(y))))


def render(r, side, tilt=TILT, body=IVORY, pips=PIP, skin=None):
    """Picture of a die with orientation r, centred on a transparent square. skin: a square
    picture for every face. The pips always go on top of it."""
    h = side / 2 * SS
    size = int(side * 1.8) * SS
    mid = size / 2
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    surf.fill((*body, 0))
    ct, st = math.cos(tilt), math.sin(tilt)
    (a, b, c), row1, row2 = r
    # Rows of the camera matrix applied to r: screen x, screen y, depth.
    d, e, f = (-(row1[i] * ct + row2[i] * st) for i in range(3))
    p, q, s = (row2[i] * ct - row1[i] * st for i in range(3))
    lx, ly, lz = (sum(LIGHT[k] * r[k][i] for k in range(3)) for i in range(3))
    half = (-0.0, -st, ct)
    half = [LIGHT[i] + half[i] for i in range(3)]
    size_h = math.sqrt(sum(v * v for v in half))
    hx, hy, hz = (sum(half[k] / size_h * r[k][i] for k in range(3)) for i in range(3))

    pts = [(mid + h * (a * x + b * y + c * z), mid + h * (d * x + e * y + f * z))
           for x, y, z in _VERTS]
    poly = pygame.draw.polygon
    ir, ig, ib = body
    for (i0, i1, i2, i3), (x, y, z) in _QUADS:
        if p * x + q * y + s * z <= -0.02:
            continue
        lit = lx * x + ly * y + lz * z
        lit = .50 + .52 * lit if lit > 0 else .50
        shine = hx * x + hy * y + hz * z
        shine = 70 * shine ** 40 if shine > .85 else 0
        poly(surf, (min(255, int(ir * lit + shine)), min(255, int(ig * lit + shine)),
                    min(255, int(ib * lit + shine))), (pts[i0], pts[i1], pts[i2], pts[i3]))

    ax, bx, cx, dy, ey, fy = h * a, h * b, h * c, h * d, h * e, h * f
    for (x, y, z), rings in _WIDE if skin else _RINGS:
        if p * x + q * y + s * z <= 0.03:
            continue
        lit = .5 + .5 * max(0, lx * x + ly * y + lz * z)
        rim_color = [int(k * lit * .80) for k in body]
        pip_color = [int(k * (.6 + .4 * lit)) for k in pips]
        if skin:
            (n0, n1, n2), (u0, u1, u2), (v0, v1, v2) = _BY_NORMAL[x, y, z]
            _paste(surf, skin, mid + ax * n0 + bx * n1 + cx * n2, mid + dy * n0 + ey * n1 + fy * n2,
                   SKIN * (ax * u0 + bx * u1 + cx * u2), SKIN * (dy * u0 + ey * u1 + fy * u2),
                   -SKIN * (ax * v0 + bx * v1 + cx * v2), -SKIN * (dy * v0 + ey * v1 + fy * v2), lit)
            rim_color = [int(k * lit) for k in (PIP if light_color(pips) else IVORY)]     # shows on any picture
        for rim, pip in rings:
            poly(surf, rim_color, [(mid + ax * x + bx * y + cx * z, mid + dy * x + ey * y + fy * z)
                                   for x, y, z in rim])
            poly(surf, pip_color, [(mid + ax * x + bx * y + cx * z, mid + dy * x + ey * y + fy * z)
                                   for x, y, z in pip])
    return pygame.transform.smoothscale(surf, (size // SS, size // SS))


still = lru_cache(maxsize=128)(render)      # for dice that do not move


@lru_cache(maxsize=64)
def shadow(side, soft):
    """Blurred contact shadow; soft 0 (touching) to 5 (high up)."""
    blur = max(2, int(side * (.10 + .05 * soft)))
    pad = blur * 3
    s = pygame.Surface((side + pad * 2, side + pad * 2), pygame.SRCALPHA)
    pygame.draw.rect(s, (2, 10, 12, 215 - 28 * soft), (pad, pad, side, int(side * .92)),
                     border_radius=side // 4)
    return pygame.transform.gaussian_blur(s, blur)


class Throw:
    """One die's flight from start to target, ending with `face` on top."""
    # (duration share, height in die sides) of each hop; the first is the fall in.
    HOPS = ((.34, 1.9), (.22, .8), (.15, .3), (.09, .1))

    def __init__(self, face, start, target, side, delay=0.0):
        self.start, self.target, self.side = start, target, side
        self.delay = delay
        self.time = random.uniform(1.25, 1.6)
        dx, dy = target[0] - start[0], -(target[1] - start[1])   # screen to world
        heading = math.atan2(dy, dx)
        self.axis = (-dy, dx, 0)
        quarter = random.randrange(4) * _Q
        self.final = mul(rot((0, 0, 1), heading + quarter), FACE_UP[face])
        self.turns = math.hypot(dx, dy) / (side * .62) * random.uniform(.9, 1.15)
        self.spin = random.uniform(-1.6, 1.6)
        self.age = 0.0
        self.landed = 0
        self.r, self.pos, self.z = self.final, start, side

    @property
    def done(self):
        return self.age >= self.delay + self.time

    def update(self, dt):
        """Advance; returns how hard the die hit the tray this step (0 = no hit)."""
        self.age += dt
        u = max(0.0, min(1.0, (self.age - self.delay) / self.time))
        go = 1 - (1 - u) ** 1.9
        self.pos = tuple(a + (b - a) * go for a, b in zip(self.start, self.target))
        left = self.turns * (1 - u) ** 1.9 / _Q
        whole = math.floor(left)
        part = left - whole
        ease = part * part * (3 - 2 * part)          # tip over, then drop flat
        blend = min(1, max(0, (u - .55) / .3))       # only once it is rolling on the felt
        left = (whole + part + (ease - part) * blend) * _Q
        self.r = mul(mul(rot((0, 0, 1), self.spin * (1 - u) ** 3), rot(self.axis, -left)), self.final)
        hop = hit = 0
        at = 0
        for i, (share, height) in enumerate(self.HOPS):
            if at <= u < at + share:
                k = (u - at) / share
                hop = height * (1 - k * k) if i == 0 else height * 4 * k * (1 - k)
            at += share
            if u >= at and self.landed == i:
                self.landed = i + 1
                hit = (1.0, .6, .35, .2)[i]
        support = sum(abs(v) for v in self.r[2]) / 2   # keeps the lowest corner on the felt
        self.z = self.side * (hop + max(.5, support * .93 if support > .54 else .5))
        return hit


def screen_lift(z, side):
    """How far up the screen a die centre at height z sits above a resting one."""
    return (z - side / 2) * math.sin(TILT)
