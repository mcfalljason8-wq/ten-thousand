"""Pictures on dice, on the back of cards and next to names. The server says who may use which ones and hands them out; this device
keeps them, so that they also work without a connection. None of them are part of the game itself."""
from .net import SETS, read_large, read_picture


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
        for skin in settings.wear + settings.hold + settings.show:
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

    def keep_up(self, line):
        """Every frame while signed in: what the server says about them, and what we still need."""
        cfg = self.settings
        if line.sets is not None:
            (cfg.sets, cfg.won, self.news), line.sets = line.sets, None
            cfg.owed = [[name, s] for name, s in cfg.owed if name != line.name or s not in cfg.won]
            cfg.save()
            for name, s in cfg.owed:            # won while there was no connection
                if name == line.name:
                    self.claim(line, s)
        if line.skins is not None:
            skins, wear, hold, show = line.skins
            line.skins = None
            for skin in [s for s in self.pictures if skins.get(s) != cfg.skins.get(s)]:
                del self.pictures[skin]
            for skin in [s for s in self.large if line.large.get(s) != cfg.large.get(s)]:
                del self.large[skin]
            if cfg.skin not in wear:            # a new one goes on at once, unless it was won: that is asked
                cfg.skin = next((s for s in wear if s not in cfg.wear and not set_of(s)), "")
            if cfg.face not in show:
                cfg.face = next((s for s in show if s not in cfg.show and not set_of(s)), "")
            if cfg.back not in hold:
                cfg.back = next((s for s in hold if s not in cfg.hold and not set_of(s)), "")
            cfg.skins, cfg.wear, cfg.hold, cfg.show, cfg.large = skins, wear, hold, show, line.large
            cfg.save()
            line.look(*cfg.look)
        while line.pictures:
            skin, data, large = line.pictures.popleft()
            path = self.big_path(skin) if large else self.path(skin)
            if path and (read_large(data) == cfg.large[skin] if large else read_picture(data) == cfg.skins[skin][1]):
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                except OSError:
                    pass
        news = (line.purse or {}).get("news") or {"ranking": []}
        faces = {look[2] for look in line.looks.values()} | {skin for row in news["ranking"] for skin in row[4:]}
        for skin in {*cfg.wear, *cfg.hold, *cfg.show, *line.wearing, *line.holding, *faces} & set(cfg.skins):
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

    def forget(self):
        """Signed out: they belong to the account."""
        cfg = self.settings
        cfg.won, self.news = [], []
        cfg.wear, cfg.skin, cfg.hold, cfg.back, cfg.show, cfg.face = [], "", [], "", [], ""
