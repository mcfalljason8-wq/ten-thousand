"""Pictures on dice, on the back of cards and dominoes, next to names and of the games themselves. The server says who may use which ones and hands them out; this device
keeps them, so that they also work without a connection. None of them are part of the game itself."""
import time

from .net import SETS, read_banner, read_large, read_picture


def set_of(skin):
    """The set a picture belongs to, or None if it is not one of those that are won."""
    s = skin.rpartition("-")[0]
    return s if s in SETS else None


class Skins:
    def __init__(self, settings, folder, load):
        self.settings, self.folder = settings, folder
        self.load = load                        # (skin, file) -> the picture, or None if it is damaged
        self.pictures = {}                      # skin -> its picture
        self.large = {}                         # skin -> its large picture
        self.asked = {}                         # (line, skin) we are waiting for
        self.news = []                          # sets we have won and have not been shown yet
        for skin in settings.wear + settings.hold + settings.show + settings.tops:
            self.get(skin)

    def path(self, skin):
        about = self.settings.skins.get(skin)
        return about and self.folder / f"{skin}-{about[1]}.png"

    def get(self, skin):
        """The picture, or None while there is none."""
        if skin and skin not in self.pictures:
            path = self.path(skin)
            picture = self.load(skin, path) if path and path.exists() else None
            if picture:
                self.pictures[skin] = picture
        return self.pictures.get(skin)

    def big_path(self, skin):
        digest = self.settings.large.get(skin)
        return digest and self.folder / f"{skin}-{digest}.large"

    def big(self, skin):
        """The large picture, or the usual one while there is none."""
        if skin and skin not in self.large:
            path = self.big_path(skin)
            picture = self.load(skin + "+", path) if path and path.exists() else None
            if picture:
                self.large[skin] = picture
        return self.large.get(skin) or self.get(skin)

    # -- the pictures of the games on the first screen --
    def soon(self, game):
        """Whether the server says that this game is still to come."""
        return self.settings.banners.get(game, ("", False))[1]

    def banner_path(self, game):
        about = self.settings.banners.get(game)
        return about and self.folder / f"banner-{game}-{about[0]}.picture"

    def banner(self, game):
        """The server's picture of a game, or None to show our own."""
        name = "banner-" + game
        if name not in self.pictures:
            path = self.banner_path(game)
            picture = self.load(name, path) if path and path.exists() else None
            if picture:
                self.pictures[name] = picture
        return self.pictures.get(name)

    def keep_banners(self, line):
        cfg = self.settings
        if line.banners is not None:
            for game in {*cfg.banners, *line.banners}:
                if cfg.banners.get(game) != line.banners.get(game):
                    self.pictures.pop("banner-" + game, None)
            cfg.banners, line.banners = line.banners, None
            cfg.save()
        while line.prints:
            game, data = line.prints.popleft()
            if game in cfg.banners and read_banner(data, game) == cfg.banners[game][0]:
                self.keep(self.banner_path(game), data)
        for game, (digest, _) in cfg.banners.items():
            if "banners" in line.can and self.asked.get("banner " + game) != (line, digest) and not self.banner_path(game).exists():
                self.asked["banner " + game] = line, digest
                line.say(t="banner", id=game)

    @staticmethod
    def keep(path, data):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        except OSError:
            pass

    def keep_up(self, line):
        """Every frame while signed in: what the server says about them, and what we still need."""
        cfg = self.settings
        self.keep_banners(line)
        if line.sets is not None:
            (cfg.sets, cfg.won, self.news), line.sets = line.sets, None
            cfg.owed = [[name, s] for name, s in cfg.owed if name != line.name or s not in cfg.won]
            cfg.save()
            for name, s in cfg.owed:            # won while there was no connection
                # A server that does not know this set yet answers with the same again, so not at once.
                if name == line.name and time.monotonic() - self.asked.get("claim " + s, -99) > 30:
                    self.asked["claim " + s] = time.monotonic()
                    self.claim(line, s)
        if "earn" in line.can and any(name == line.name for name, _ in cfg.deeds):
            owed = [[name, deed] for name, deed in cfg.deeds if name != line.name or deed not in line.deeds]
            if owed != cfg.deeds:
                cfg.deeds = owed
                cfg.save()
            for name, deed in owed:             # done while there was no connection
                if name == line.name and time.monotonic() - self.asked.get("earn " + deed, -99) > 30:
                    self.asked["earn " + deed] = time.monotonic()
                    line.say(t="earn", what=deed)
        if line.skins is not None:
            skins, wear, hold, show, tops = line.skins
            line.skins = None
            for skin in [s for s in self.pictures if not s.startswith("banner-") and skins.get(s) != cfg.skins.get(s)]:
                del self.pictures[skin]
            for skin in [s for s in self.large if line.large.get(s) != cfg.large.get(s)]:
                del self.large[skin]
            if cfg.skin not in wear:            # a new one goes on at once, unless it was won: that is asked
                cfg.skin = next((s for s in wear if s not in cfg.wear and not set_of(s)), "")
            if cfg.face not in show:
                cfg.face = next((s for s in show if s not in cfg.show and not set_of(s)), "")
            if cfg.back not in hold:
                cfg.back = next((s for s in hold if s not in cfg.hold and not set_of(s)), "")
            if cfg.top not in tops:
                cfg.top = next((s for s in tops if s not in cfg.tops and not set_of(s)), "")
            cfg.skins, cfg.wear, cfg.hold, cfg.show, cfg.tops, cfg.large = skins, wear, hold, show, tops, line.large
            cfg.save()
            line.look(*cfg.look)
        while line.pictures:
            skin, data, large = line.pictures.popleft()
            path = self.big_path(skin) if large else self.path(skin)
            if path and (read_large(data) == cfg.large[skin] if large else read_picture(data) == cfg.skins[skin][1]):
                self.keep(path, data)
        news = (line.purse or {}).get("news") or {"ranking": []}
        faces = {look[2] for look in line.looks.values()} | {skin for row in news["ranking"] for skin in row[4:]}
        for skin in {*cfg.wear, *cfg.hold, *cfg.show, *cfg.tops, line.bone, *line.tops, *line.wearing, *line.holding, *faces} & set(cfg.skins):
            if self.asked.get(skin) != (line, cfg.skins[skin]) and self.get(skin) is None:
                self.asked[skin] = line, cfg.skins[skin]
                line.say(t="skin", id=skin)
            if skin in cfg.large and self.asked.get(skin + "+") != (line, cfg.large[skin]) and not self.big_path(skin).exists():
                self.asked[skin + "+"] = line, cfg.large[skin]
                line.say(t="skin", id=skin, large=True)

    @staticmethod
    def claim(line, s):
        if "sets" in line.can:
            game, level = SETS[s]
            line.say(t="beat", game=game, level=level)

    def signature(self, skin):
        """Whether it is an avatar that was made for someone, and has a large picture for the show around a game."""
        return bool(skin) and skin in self.settings.large and not set_of(skin) and self.get(skin) is not None

    def forget(self):
        """Signed out: they belong to the account."""
        cfg = self.settings
        cfg.won, self.news = [], []
        cfg.wear, cfg.skin, cfg.hold, cfg.back, cfg.show, cfg.face, cfg.tops, cfg.top = [], "", [], "", [], "", [], ""
